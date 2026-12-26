"""SQLite database helpers and safe legacy-schema migration for SMARTPARK."""
from pathlib import Path
import sqlite3
from datetime import datetime
from flask import current_app, g
from werkzeug.security import generate_password_hash

DEMO_LOCATIONS = [
    {
        "code": "CENTRAL", "name": "Central Bengaluru Parking (Demo)",
        "address": "Sample parking area near Cubbon Park, Bengaluru, Karnataka",
        "description": "Central-city demo location. Update this address and map pin to your real parking facility.",
        "latitude": 12.9763, "longitude": 77.5929,
        "prefix": "P",
    },
    {
        "code": "MALL", "name": "Mall Parking (Demo)",
        "address": "Sample mall parking area, Malleshwaram, Bengaluru, Karnataka",
        "description": "Example shopping and entertainment parking location.",
        "latitude": 13.0108, "longitude": 77.5550,
        "prefix": "MALL-P",
    },
    {
        "code": "STATION", "name": "Railway Station Parking (Demo)",
        "address": "Sample railway station parking area, Majestic, Bengaluru, Karnataka",
        "description": "Example railway and bus interchange parking location.",
        "latitude": 12.9767, "longitude": 77.5713,
        "prefix": "STN-P",
    },
    {
        "code": "HOSPITAL", "name": "Hospital Parking (Demo)",
        "address": "Sample hospital parking area, Bengaluru, Karnataka",
        "description": "Example hospital visitor parking location.",
        "latitude": 12.9591, "longitude": 77.5741,
        "prefix": "HOSP-P",
    },
]

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'customer' CHECK(role IN ('customer','admin')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    location_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    description TEXT DEFAULT '',
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS parking_slots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    location_id INTEGER REFERENCES locations(id),
    slot_code TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'Available'
        CHECK(status IN ('Available','Reserved','Occupied')),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_code TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL,
    slot_id INTEGER NOT NULL,
    vehicle_number TEXT NOT NULL,
    vehicle_type TEXT NOT NULL,
    entry_time TEXT NOT NULL,
    expected_exit_time TEXT NOT NULL,
    amount REAL NOT NULL,
    booking_status TEXT NOT NULL DEFAULT 'Pending Payment',
    created_at TEXT NOT NULL,
    FOREIGN KEY(user_id) REFERENCES users(id),
    FOREIGN KEY(slot_id) REFERENCES parking_slots(id)
);
CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    transaction_id TEXT NOT NULL UNIQUE,
    booking_id INTEGER NOT NULL,
    amount REAL NOT NULL,
    payment_method TEXT NOT NULL,
    payment_status TEXT NOT NULL,
    payment_time TEXT NOT NULL,
    utr_number TEXT,
    verified_by INTEGER,
    verified_at TEXT,
    note TEXT,
    FOREIGN KEY(booking_id) REFERENCES bookings(id),
    FOREIGN KEY(verified_by) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings(user_id);
CREATE INDEX IF NOT EXISTS idx_bookings_slot_status ON bookings(slot_id, booking_status);
CREATE INDEX IF NOT EXISTS idx_payments_booking ON payments(booking_id);
CREATE INDEX IF NOT EXISTS idx_payments_status ON payments(payment_status);
"""


def get_db():
    if "db" not in g:
        db_path = current_app.config["DATABASE"]
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(db_path, timeout=15)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 15000")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _column_exists(connection, table, column):
    return any(row["name"] == column for row in connection.execute(f"PRAGMA table_info({table})"))


def init_db(app):
    """Create current schema, migrate older single-location databases, and seed demo locations."""
    Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(app.config["DATABASE"])
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA)

    # Older SMARTPARK databases have parking_slots without location_id.
    if not _column_exists(connection, "parking_slots", "location_id"):
        connection.execute("ALTER TABLE parking_slots ADD COLUMN location_id INTEGER REFERENCES locations(id)")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_slots_location ON parking_slots(location_id)")

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    location_ids = {}
    for item in DEMO_LOCATIONS:
        connection.execute(
            """INSERT OR IGNORE INTO locations
               (location_code,name,address,description,latitude,longitude,is_active,created_at,updated_at)
               VALUES(?,?,?,?,?,?,1,?,?)""",
            (item["code"], item["name"], item["address"], item["description"],
             item["latitude"], item["longitude"], now, now),
        )
        row = connection.execute("SELECT id FROM locations WHERE location_code=?", (item["code"],)).fetchone()
        location_ids[item["code"]] = row["id"]

    # Preserve every legacy slot by attaching it to the central demo location.
    central_id = location_ids["CENTRAL"]
    connection.execute("UPDATE parking_slots SET location_id=? WHERE location_id IS NULL", (central_id,))

    # Ensure every demo location has 12 spaces. Existing status values are not overwritten.
    for item in DEMO_LOCATIONS:
        location_id = location_ids[item["code"]]
        for number in range(1, 13):
            slot_code = f"{item['prefix']}-{number:02d}"
            connection.execute(
                """INSERT OR IGNORE INTO parking_slots(location_id,slot_code,status,updated_at)
                   VALUES(?,?,'Available',?)""",
                (location_id, slot_code, now),
            )

    admin_email = app.config["ADMIN_EMAIL"].strip().lower()
    existing = connection.execute("SELECT id FROM users WHERE email = ?", (admin_email,)).fetchone()
    if existing is None:
        connection.execute(
            "INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)",
            ("SMARTPARK Admin", admin_email,
             generate_password_hash(app.config["ADMIN_PASSWORD"]), "admin", now),
        )

    connection.commit()
    connection.close()
