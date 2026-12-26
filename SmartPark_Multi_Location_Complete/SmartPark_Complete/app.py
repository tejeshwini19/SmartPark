"""SMARTPARK - multi-location smart parking reservation system."""
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
import os
import re
import secrets
import sqlite3

from flask import (
    Flask, flash, jsonify, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from database import close_db, get_db, init_db
from parking_slots import analyze_parking_image

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png"}
ACTIVE_BOOKING_STATUSES = ("Pending Payment", "Pending Verification", "Confirmed")

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SMARTPARK_SECRET_KEY", "change-this-development-secret-key"),
    DATABASE=os.environ.get("SMARTPARK_DATABASE", str(BASE_DIR / "instance" / "smartpark.db")),
    ADMIN_EMAIL=os.environ.get("SMARTPARK_ADMIN_EMAIL", "admin@smartpark.local"),
    ADMIN_PASSWORD=os.environ.get("SMARTPARK_ADMIN_PASSWORD", "Admin@12345"),
    MAX_CONTENT_LENGTH=8 * 1024 * 1024,
    UPLOAD_FOLDER=str(BASE_DIR / "static" / "uploads"),
)
app.teardown_appcontext(close_db)

with app.app_context():
    init_db(app)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in as administrator.", "warning")
            return redirect(url_for("login"))
        if session.get("role") != "admin":
            flash("Administrator access is required.", "danger")
            return redirect(url_for("parking"))
        return view(*args, **kwargs)
    return wrapped


def get_location(location_id, active_only=True):
    sql = "SELECT * FROM locations WHERE id=?"
    if active_only:
        sql += " AND is_active=1"
    return get_db().execute(sql, (location_id,)).fetchone()


def location_map_links(location):
    """Build OpenStreetMap embed and open-map URLs from admin-entered coordinates."""
    lat = float(location["latitude"])
    lon = float(location["longitude"])
    bbox = f"{lon - 0.008:.6f}%2C{lat - 0.006:.6f}%2C{lon + 0.008:.6f}%2C{lat + 0.006:.6f}"
    embed_url = f"https://www.openstreetmap.org/export/embed.html?bbox={bbox}&layer=mapnik&marker={lat:.6f}%2C{lon:.6f}"
    map_url = f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=16/{lat:.6f}/{lon:.6f}"
    return embed_url, map_url


def get_owned_booking(booking_code):
    return get_db().execute(
        """SELECT b.*, s.slot_code, s.location_id, l.name AS location_name,
                  l.address AS location_address, l.latitude, l.longitude,
                  u.name AS customer_name, u.email
           FROM bookings b
           JOIN parking_slots s ON s.id=b.slot_id
           JOIN locations l ON l.id=s.location_id
           JOIN users u ON u.id=b.user_id
           WHERE b.booking_code=? AND b.user_id=? LIMIT 1""",
        (booking_code, session["user_id"]),
    ).fetchone()


def format_elapsed(seconds):
    seconds = max(0, int(seconds))
    minutes = seconds // 60
    days, remaining_minutes = divmod(minutes, 24 * 60)
    hours, mins = divmod(remaining_minutes, 60)
    if days:
        return f"{days}d {hours}h {mins}m"
    if hours:
        return f"{hours}h {mins}m"
    return f"{mins}m"


def get_parking_overview(location_id):
    """Read only the selected location's slots and calculate live booking status."""
    rows = get_db().execute(
        """SELECT s.id,s.location_id,s.slot_code,s.status AS stored_status,s.updated_at,
                  b.id AS booking_id,b.booking_code,b.vehicle_number,b.vehicle_type,
                  b.entry_time,b.expected_exit_time,b.booking_status,u.name AS customer_name
           FROM parking_slots s
           LEFT JOIN bookings b ON b.id=(
               SELECT b2.id FROM bookings b2
               WHERE b2.slot_id=s.id AND b2.booking_status IN (?,?,?)
               ORDER BY b2.id DESC LIMIT 1
           )
           LEFT JOIN users u ON u.id=b.user_id
           WHERE s.location_id=?
           ORDER BY s.id""",
        (*ACTIVE_BOOKING_STATUSES, location_id),
    ).fetchall()

    now = datetime.now()
    slots = []
    for row in rows:
        slot = dict(row)
        expected_exit = None
        if slot.get("expected_exit_time"):
            try:
                expected_exit = datetime.strptime(slot["expected_exit_time"], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                expected_exit = None
        has_active_booking = slot.get("booking_id") is not None
        is_overdue = bool(has_active_booking and expected_exit and now > expected_exit)
        if is_overdue:
            display_status = "Time Limit Exceeded"
            overdue_seconds = int((now - expected_exit).total_seconds())
        elif has_active_booking:
            display_status = "Reserved"
            overdue_seconds = 0
        else:
            display_status = slot["stored_status"]
            overdue_seconds = 0
        css_status = {
            "Available": "available", "Reserved": "reserved", "Occupied": "occupied",
            "Time Limit Exceeded": "time-limit-exceeded",
        }.get(display_status, "occupied")
        slot.update({
            "status": display_status,
            "status_class": css_status,
            "is_overdue": is_overdue,
            "overdue_seconds": overdue_seconds,
            "overdue_label": format_elapsed(overdue_seconds),
        })
        slots.append(slot)

    counts = {key: 0 for key in ("Available", "Reserved", "Occupied", "Time Limit Exceeded")}
    for slot in slots:
        counts[slot["status"]] = counts.get(slot["status"], 0) + 1
    signature = "|".join(
        f"{slot['id']}:{slot['status']}:{slot.get('booking_code') or ''}:"
        f"{slot.get('booking_status') or ''}:{slot.get('expected_exit_time') or ''}"
        for slot in slots
    )
    return slots, counts, signature


def get_location_cards():
    locations = get_db().execute(
        "SELECT * FROM locations WHERE is_active=1 ORDER BY name"
    ).fetchall()
    cards = []
    for location in locations:
        slots, counts, _signature = get_parking_overview(location["id"])
        embed_url, map_url = location_map_links(location)
        cards.append({
            "location": location,
            "total": len(slots),
            "counts": counts,
            "embed_url": embed_url,
            "map_url": map_url,
        })
    return cards


def make_transaction_id(prefix):
    return f"{prefix}-{datetime.now():%y%m%d}-{secrets.token_hex(4).upper()}"


def parse_expiry(value):
    match = re.fullmatch(r"(0[1-9]|1[0-2])/(\d{2})", value or "")
    if not match:
        return False
    month, short_year = int(match.group(1)), int(match.group(2))
    year = 2000 + short_year
    now = datetime.now()
    return (year, month) >= (now.year, now.month)


def valid_coordinates(latitude, longitude):
    try:
        lat, lon = float(latitude), float(longitude)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def admin_location_redirect(location_id=None):
    if location_id:
        return redirect(url_for("admin_dashboard", location_id=location_id))
    return redirect(url_for("admin_dashboard"))


@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("parking"))
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if len(name) < 2 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            flash("Enter a valid name and email address.", "danger")
        elif len(password) < 8:
            flash("Password must contain at least 8 characters.", "danger")
        else:
            db = get_db()
            try:
                db.execute(
                    "INSERT INTO users(name,email,password_hash,role,created_at) VALUES(?,?,?,?,?)",
                    (name, email, generate_password_hash(password), "customer", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                )
                db.commit()
                flash("Registration successful. Please log in.", "success")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("This email is already registered.", "warning")
            except Exception:
                app.logger.exception("Registration failed")
                flash("Registration could not be completed. Please try again.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]
            flash(f"Welcome, {user['name']}!", "success")
            next_url = request.args.get("next", "")
            if next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "parking"))
        flash("Incorrect email or password.", "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


@app.route("/parking")
@login_required
def parking():
    """Customer landing page: choose one of the active parking locations."""
    return render_template("parking_locations.html", location_cards=get_location_cards())


@app.route("/parking/location/<int:location_id>")
@login_required
def parking_location(location_id):
    location = get_location(location_id, active_only=True)
    if not location:
        flash("That parking location is unavailable. Please select another location.", "warning")
        return redirect(url_for("parking"))
    slots, counts, live_signature = get_parking_overview(location_id)
    embed_url, map_url = location_map_links(location)
    return render_template(
        "parking.html", location=location, map_embed_url=embed_url, map_url=map_url,
        slots=slots, counts=counts, live_signature=live_signature, allow_booking=True,
    )


@app.route("/api/parking/status")
@login_required
def parking_status_api():
    try:
        location_id = int(request.args.get("location_id", ""))
    except ValueError:
        return jsonify({"error": "A valid location_id is required."}), 400
    location = get_location(location_id, active_only=False)
    if not location:
        return jsonify({"error": "Location not found."}), 404
    slots, counts, signature = get_parking_overview(location_id)
    public_slots = [{
        "id": slot["id"], "slot_code": slot["slot_code"], "status": slot["status"],
        "booking_code": slot.get("booking_code"),
        "expected_exit_time": slot.get("expected_exit_time"),
        "overdue_seconds": slot["overdue_seconds"],
    } for slot in slots]
    return jsonify({
        "location_id": location_id, "slots": public_slots, "counts": counts,
        "signature": signature, "checked_at": datetime.now().strftime("%H:%M:%S"),
    })


@app.route("/book/<int:slot_id>", methods=["POST"])
@login_required
def create_booking(slot_id):
    db = get_db()
    slot = db.execute("SELECT * FROM parking_slots WHERE id=?", (slot_id,)).fetchone()
    vehicle_number = request.form.get("vehicle_number", "").strip().upper()
    vehicle_type = request.form.get("vehicle_type", "Car").strip()
    try:
        hours = int(request.form.get("hours", "1"))
    except ValueError:
        hours = 0
    location_id = slot["location_id"] if slot else None
    location = get_location(location_id, active_only=True) if location_id else None
    if not slot or not location or slot["status"] != "Available":
        flash("This parking slot is no longer available. Please choose another.", "warning")
        return redirect(url_for("parking_location", location_id=location_id) if location_id else url_for("parking"))
    if (not re.fullmatch(r"[A-Z0-9 -]{5,15}", vehicle_number) or
            vehicle_type not in {"Car", "Bike", "Scooter", "Other"} or not 1 <= hours <= 12):
        flash("Enter a valid vehicle number, vehicle type and duration (1–12 hours).", "danger")
        return redirect(url_for("parking_location", location_id=location_id))

    now = datetime.now()
    booking_code = "SP" + now.strftime("%y%m%d") + secrets.token_hex(3).upper()
    entry = now.strftime("%Y-%m-%d %H:%M:%S")
    exit_time = (now + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    amount = float(hours * 20)
    try:
        db.execute("BEGIN IMMEDIATE")
        fresh_slot = db.execute("SELECT status,location_id FROM parking_slots WHERE id=?", (slot_id,)).fetchone()
        if not fresh_slot or fresh_slot["status"] != "Available" or fresh_slot["location_id"] != location_id:
            db.rollback()
            flash("Another customer just reserved this slot. Please choose another.", "warning")
            return redirect(url_for("parking_location", location_id=location_id))
        db.execute(
            """INSERT INTO bookings(booking_code,user_id,slot_id,vehicle_number,vehicle_type,
               entry_time,expected_exit_time,amount,booking_status,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (booking_code, session["user_id"], slot_id, vehicle_number, vehicle_type,
             entry, exit_time, amount, "Pending Payment", entry),
        )
        db.execute("UPDATE parking_slots SET status='Reserved',updated_at=? WHERE id=?", (entry, slot_id))
        db.commit()
    except Exception:
        db.rollback()
        app.logger.exception("Booking creation failed")
        flash("Booking could not be created. Please try again.", "danger")
        return redirect(url_for("parking_location", location_id=location_id))
    return redirect(url_for("booking_details", booking_code=booking_code))


@app.route("/booking/<booking_code>")
@login_required
def booking_details(booking_code):
    booking = get_owned_booking(booking_code)
    if not booking:
        flash("Booking not found.", "danger")
        return redirect(url_for("parking"))
    return render_template("booking.html", booking=booking)


@app.route("/payment/<booking_code>")
@login_required
def payment(booking_code):
    booking = get_owned_booking(booking_code)
    if not booking:
        flash("Booking not found.", "danger")
        return redirect(url_for("parking"))
    if booking["booking_status"] != "Pending Payment":
        existing = get_db().execute(
            "SELECT transaction_id FROM payments WHERE booking_id=? ORDER BY id DESC LIMIT 1",
            (booking["id"],),
        ).fetchone()
        if existing:
            return redirect(url_for("payment_result", transaction_id=existing["transaction_id"]))
        flash("This booking is not awaiting payment.", "warning")
        return redirect(url_for("booking_details", booking_code=booking_code))
    qr_exists = (BASE_DIR / "static" / "phonepe_qr.jpeg").exists()
    return render_template("payment.html", booking=booking, qr_exists=qr_exists)


@app.route("/pay/<booking_code>", methods=["POST"])
@login_required
def submit_payment(booking_code):
    db = get_db()
    booking = get_owned_booking(booking_code)
    if not booking:
        flash("Booking not found.", "danger")
        return redirect(url_for("parking"))
    if booking["booking_status"] != "Pending Payment":
        flash("A payment has already been submitted for this booking.", "warning")
        return redirect(url_for("booking_details", booking_code=booking_code))

    method = request.form.get("payment_method", "").strip()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if method == "UPI":
        utr = request.form.get("utr_number", "").strip()
        if not re.fullmatch(r"\d{12}", utr):
            flash("Enter the 12-digit UTR shown in your UPI transaction history.", "danger")
            return redirect(url_for("payment", booking_code=booking_code))
        transaction_id = make_transaction_id("UPI")
        db.execute(
            """INSERT INTO payments(transaction_id,booking_id,amount,payment_method,payment_status,
               payment_time,utr_number,note) VALUES(?,?,?,?,?,?,?,?)""",
            (transaction_id, booking["id"], booking["amount"], "PhonePe UPI", "Pending Verification",
             now, utr, "Customer submitted UTR; admin must verify in the actual UPI account."),
        )
        db.execute("UPDATE bookings SET booking_status='Pending Verification' WHERE id=?", (booking["id"],))
        db.commit()
        return redirect(url_for("payment_result", transaction_id=transaction_id))

    if method == "CARD_DEMO":
        # Demo-only validation. Card number, expiry and CVV are never persisted.
        card_name = request.form.get("card_name", "").strip()
        card_number = re.sub(r"\s+", "", request.form.get("card_number", ""))
        expiry = request.form.get("expiry", "").strip()
        cvv = request.form.get("cvv", "").strip()
        if (not card_name or card_number != "4242424242424242" or
                not parse_expiry(expiry) or cvv != "123"):
            flash("For the demo only, use the sample card number, a future MM/YY expiry and CVV 123.", "danger")
            return redirect(url_for("payment", booking_code=booking_code))
        transaction_id = make_transaction_id("DEMO")
        db.execute(
            """INSERT INTO payments(transaction_id,booking_id,amount,payment_method,payment_status,
               payment_time,note) VALUES(?,?,?,?,?,?,?)""",
            (transaction_id, booking["id"], booking["amount"], "Card (Demo)", "Demo Successful",
             now, "Simulated classroom transaction; no bank was contacted."),
        )
        db.execute("UPDATE bookings SET booking_status='Confirmed' WHERE id=?", (booking["id"],))
        db.commit()
        return redirect(url_for("payment_result", transaction_id=transaction_id))

    flash("Please select one of the available payment methods.", "danger")
    return redirect(url_for("payment", booking_code=booking_code))


@app.route("/payment-result/<transaction_id>")
@login_required
def payment_result(transaction_id):
    payment_row = get_db().execute(
        """SELECT p.*,b.booking_code,b.vehicle_number,b.vehicle_type,b.entry_time,
                  b.expected_exit_time,b.booking_status,s.slot_code,l.name AS location_name,
                  l.address AS location_address,u.name AS customer_name
           FROM payments p JOIN bookings b ON b.id=p.booking_id
           JOIN parking_slots s ON s.id=b.slot_id JOIN locations l ON l.id=s.location_id
           JOIN users u ON u.id=b.user_id
           WHERE p.transaction_id=? AND b.user_id=? LIMIT 1""",
        (transaction_id, session["user_id"]),
    ).fetchone()
    if not payment_row:
        flash("Payment record not found.", "danger")
        return redirect(url_for("payments"))
    return render_template("payment_result.html", payment=payment_row)


@app.route("/payments")
@login_required
def payments():
    rows = get_db().execute(
        """SELECT p.*,b.booking_code,s.slot_code,l.name AS location_name
           FROM payments p JOIN bookings b ON b.id=p.booking_id
           JOIN parking_slots s ON s.id=b.slot_id JOIN locations l ON l.id=s.location_id
           WHERE b.user_id=? ORDER BY p.id DESC""",
        (session["user_id"],),
    ).fetchall()
    return render_template("payments.html", payments=rows)


@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    try:
        location_id = int(request.args.get("location_id", ""))
    except ValueError:
        location_id = None
    locations = db.execute("SELECT * FROM locations ORDER BY is_active DESC,name").fetchall()
    selected = get_location(location_id, active_only=False) if location_id else None
    if not selected and locations:
        selected = locations[0]
    if selected:
        slots, counts, live_signature = get_parking_overview(selected["id"])
    else:
        slots, counts, live_signature = [], {k: 0 for k in ("Available", "Reserved", "Occupied", "Time Limit Exceeded")}, ""
    stats = {
        "customers": db.execute("SELECT COUNT(*) FROM users WHERE role='customer'").fetchone()[0],
        "slots": len(slots), "available": counts["Available"], "reserved": counts["Reserved"],
        "occupied": counts["Occupied"], "exceeded": counts["Time Limit Exceeded"],
        "pending": db.execute("SELECT COUNT(*) FROM payments WHERE payment_status='Pending Verification'").fetchone()[0],
        "locations": db.execute("SELECT COUNT(*) FROM locations WHERE is_active=1").fetchone()[0],
    }
    recent = db.execute(
        """SELECT b.*,u.name AS customer_name,s.slot_code,l.name AS location_name
           FROM bookings b JOIN users u ON u.id=b.user_id
           JOIN parking_slots s ON s.id=b.slot_id JOIN locations l ON l.id=s.location_id
           ORDER BY b.id DESC LIMIT 10"""
    ).fetchall()
    map_embed_url = map_url = None
    if selected:
        map_embed_url, map_url = location_map_links(selected)
    return render_template(
        "admin_dashboard.html", stats=stats, slots=slots, recent=recent,
        live_signature=live_signature, allow_booking=False, locations=locations,
        selected_location=selected, location=selected, map_embed_url=map_embed_url, map_url=map_url,
    )


@app.route("/admin/locations", methods=["GET", "POST"])
@admin_required
def admin_locations():
    db = get_db()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        address = request.form.get("address", "").strip()
        description = request.form.get("description", "").strip()
        coords = valid_coordinates(request.form.get("latitude"), request.form.get("longitude"))
        try:
            slot_count = int(request.form.get("slot_count", "12"))
        except ValueError:
            slot_count = 0
        if len(name) < 3 or len(address) < 5 or not coords or not 1 <= slot_count <= 100:
            flash("Enter a location name, full address, valid map coordinates and 1–100 slots.", "danger")
        else:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            code = "LOC-" + secrets.token_hex(3).upper()
            try:
                cursor = db.execute(
                    """INSERT INTO locations(location_code,name,address,description,latitude,longitude,
                       is_active,created_at,updated_at) VALUES(?,?,?,?,?,?,1,?,?)""",
                    (code, name, address, description, coords[0], coords[1], now, now),
                )
                new_location_id = cursor.lastrowid
                for number in range(1, slot_count + 1):
                    db.execute(
                        "INSERT INTO parking_slots(location_id,slot_code,status,updated_at) VALUES(?,?,'Available',?)",
                        (new_location_id, f"L{new_location_id}-P-{number:02d}", now),
                    )
                db.commit()
                flash(f"{name} added with {slot_count} parking spaces.", "success")
                return redirect(url_for("admin_dashboard", location_id=new_location_id))
            except sqlite3.IntegrityError:
                db.rollback()
                flash("This location could not be added because its data conflicts with an existing record.", "danger")
    locations = db.execute(
        """SELECT l.*,COUNT(s.id) AS slot_count FROM locations l
           LEFT JOIN parking_slots s ON s.location_id=l.id
           GROUP BY l.id ORDER BY l.is_active DESC,l.name"""
    ).fetchall()
    return render_template("admin_locations.html", locations=locations)


@app.route("/admin/locations/<int:location_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_edit_location(location_id):
    db = get_db()
    location = get_location(location_id, active_only=False)
    if not location:
        flash("Location not found.", "danger")
        return redirect(url_for("admin_locations"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        address = request.form.get("address", "").strip()
        description = request.form.get("description", "").strip()
        coords = valid_coordinates(request.form.get("latitude"), request.form.get("longitude"))
        is_active = 1 if request.form.get("is_active") == "on" else 0
        if len(name) < 3 or len(address) < 5 or not coords:
            flash("Enter a location name, address and valid latitude/longitude.", "danger")
        else:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            db.execute(
                """UPDATE locations SET name=?,address=?,description=?,latitude=?,longitude=?,
                   is_active=?,updated_at=? WHERE id=?""",
                (name, address, description, coords[0], coords[1], is_active, now, location_id),
            )
            db.commit()
            flash("Location details updated.", "success")
            return redirect(url_for("admin_locations"))
    return render_template("admin_edit_location.html", location=location)


@app.route("/admin/slots/<int:slot_id>", methods=["POST"])
@admin_required
def admin_update_slot(slot_id):
    status = request.form.get("status", "")
    if status not in {"Available", "Occupied"}:
        flash("Choose Available or Occupied.", "danger")
        return redirect(url_for("admin_dashboard"))
    db = get_db()
    slot = db.execute("SELECT * FROM parking_slots WHERE id=?", (slot_id,)).fetchone()
    location_id = slot["location_id"] if slot else None
    if not slot:
        flash("Slot not found.", "danger")
    else:
        active = db.execute(
            "SELECT id FROM bookings WHERE slot_id=? AND booking_status IN (?,?,?) LIMIT 1",
            (slot_id, *ACTIVE_BOOKING_STATUSES),
        ).fetchone()
        if active:
            flash(f"{slot['slot_code']} has an active booking. Do not overwrite its status.", "warning")
        else:
            db.execute("UPDATE parking_slots SET status=?,updated_at=? WHERE id=?",
                       (status, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), slot_id))
            db.commit()
            flash(f"{slot['slot_code']} updated to {status}.", "success")
    return admin_location_redirect(location_id)


@app.route("/admin/slots/<int:slot_id>/release", methods=["POST"])
@admin_required
def admin_release_overdue_slot(slot_id):
    db = get_db()
    row = db.execute(
        """SELECT b.id,b.expected_exit_time,b.booking_status,s.slot_code,s.location_id
           FROM bookings b JOIN parking_slots s ON s.id=b.slot_id
           WHERE b.slot_id=? AND b.booking_status IN (?,?,?) ORDER BY b.id DESC LIMIT 1""",
        (slot_id, *ACTIVE_BOOKING_STATUSES),
    ).fetchone()
    if not row:
        flash("There is no active booking to release for this slot.", "warning")
        return redirect(url_for("admin_dashboard"))
    location_id = row["location_id"]
    try:
        exit_time = datetime.strptime(row["expected_exit_time"], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        exit_time = None
    if row["booking_status"] != "Confirmed":
        flash("Resolve the pending payment first. Only a confirmed booking can be completed and released.", "warning")
    elif not exit_time or datetime.now() <= exit_time:
        flash("This reservation has not passed its expected exit time yet.", "warning")
    else:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        db.execute("UPDATE bookings SET booking_status='Completed' WHERE id=?", (row["id"],))
        db.execute("UPDATE parking_slots SET status='Available',updated_at=? WHERE id=?", (now, slot_id))
        db.commit()
        flash(f"{row['slot_code']} released. The booking is marked Completed.", "success")
    return admin_location_redirect(location_id)


@app.route("/admin/payments")
@admin_required
def admin_payments():
    rows = get_db().execute(
        """SELECT p.*,b.booking_code,b.vehicle_number,s.slot_code,l.name AS location_name,
                  u.name AS customer_name,u.email
           FROM payments p JOIN bookings b ON b.id=p.booking_id
           JOIN parking_slots s ON s.id=b.slot_id JOIN locations l ON l.id=s.location_id
           JOIN users u ON u.id=b.user_id
           ORDER BY CASE WHEN p.payment_status='Pending Verification' THEN 0 ELSE 1 END,p.id DESC"""
    ).fetchall()
    return render_template("admin_payments.html", payments=rows)


@app.route("/admin/payments/<int:payment_id>/decision", methods=["POST"])
@admin_required
def admin_payment_decision(payment_id):
    decision = request.form.get("decision", "")
    db = get_db()
    payment_row = db.execute(
        """SELECT p.*,b.id AS bid,b.slot_id,b.booking_status
           FROM payments p JOIN bookings b ON b.id=p.booking_id WHERE p.id=?""",
        (payment_id,),
    ).fetchone()
    if not payment_row:
        flash("Payment record not found.", "danger")
        return redirect(url_for("admin_payments"))
    if payment_row["payment_method"] != "PhonePe UPI" or payment_row["payment_status"] != "Pending Verification":
        flash("Only pending UPI submissions can be verified here.", "warning")
        return redirect(url_for("admin_payments"))
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if decision == "verify":
        db.execute(
            "UPDATE payments SET payment_status='Verified',verified_by=?,verified_at=?,note=? WHERE id=?",
            (session["user_id"], now, "Manually checked against the actual PhonePe transaction.", payment_id),
        )
        db.execute("UPDATE bookings SET booking_status='Confirmed' WHERE id=?", (payment_row["bid"],))
        flash("UPI payment marked Verified and booking Confirmed.", "success")
    elif decision == "reject":
        db.execute(
            "UPDATE payments SET payment_status='Rejected',verified_by=?,verified_at=?,note=? WHERE id=?",
            (session["user_id"], now, "Admin could not verify the payment. Contact the customer if needed.", payment_id),
        )
        db.execute("UPDATE bookings SET booking_status='Cancelled' WHERE id=?", (payment_row["bid"],))
        db.execute("UPDATE parking_slots SET status='Available',updated_at=? WHERE id=?",
                   (now, payment_row["slot_id"]))
        flash("UPI payment rejected; booking cancelled and slot released.", "warning")
    else:
        flash("Invalid action.", "danger")
        return redirect(url_for("admin_payments"))
    db.commit()
    return redirect(url_for("admin_payments"))


@app.route("/admin/cv", methods=["GET", "POST"])
@admin_required
def cv_demo():
    detection = None
    image_url = None
    if request.method == "POST":
        photo = request.files.get("parking_image")
        if not photo or not photo.filename:
            flash("Choose a parking-lot image first.", "warning")
        else:
            filename = secure_filename(photo.filename)
            extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
            if extension not in ALLOWED_IMAGE_EXTENSIONS:
                flash("Only JPG, JPEG and PNG images are supported.", "danger")
            else:
                token = secrets.token_hex(8)
                source_name = f"input_{token}.{extension}"
                result_name = f"result_{token}.jpg"
                source_path = Path(app.config["UPLOAD_FOLDER"]) / source_name
                output_path = Path(app.config["UPLOAD_FOLDER"]) / result_name
                source_path.parent.mkdir(parents=True, exist_ok=True)
                photo.save(source_path)
                try:
                    detection = analyze_parking_image(str(source_path), str(output_path))
                    image_url = url_for("static", filename=f"uploads/{result_name}")
                except ValueError as exc:
                    flash(str(exc), "danger")
                finally:
                    try:
                        source_path.unlink(missing_ok=True)
                    except OSError:
                        pass
    return render_template("cv_demo.html", detection=detection, image_url=image_url)


@app.errorhandler(413)
def too_large(_error):
    flash("Image is too large. Maximum upload size is 8 MB.", "danger")
    return redirect(url_for("cv_demo"))


if __name__ == "__main__":
    # Use 0.0.0.0 for Android testing on the same Wi-Fi/mobile hotspot.
    app.run(host="0.0.0.0", port=5000, debug=True, use_reloader=False)
