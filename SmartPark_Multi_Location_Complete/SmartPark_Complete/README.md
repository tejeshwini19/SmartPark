# SMARTPARK – Multi-Location Smart Parking System

A final-year BCA demonstration project using Python Flask, SQLite, HTML/CSS/JavaScript and OpenCV.

## Included features

- Customer registration, login and session handling.
- Multiple parking locations with separate parking slots and live availability.
- Four sample Bengaluru demo locations, each seeded with 12 slots (48 sample slots total).
- OpenStreetMap embed and directions link for each location.
- Admin can add a parking location with its address, latitude, longitude and number of slots.
- Admin can edit a location and activate/deactivate it for customers.
- Location-specific booking: a booking always belongs to a slot at the selected location.
- Live slot dashboard refreshed from SQLite every 10 seconds.
- Available, Reserved, Occupied and Time Limit Exceeded slot status.
- Overdue confirmed bookings stay blocked until an administrator confirms the vehicle has departed.
- PhonePe QR + 12-digit UTR submission; UPI remains pending until manual verification.
- Clearly labelled simulated card checkout; card number, expiry and CVV are not stored.
- Customer payment history and administrator UPI verification.
- OpenCV parking-image demonstration.
- PhonePe QR image included at `static/phonepe_qr.jpeg`.
- Existing single-location database is migrated by attaching its existing slots to the Central Bengaluru demo location. Existing slot records, booking rows and payments are preserved.

> The four preloaded location names/addresses and map coordinates are sample/demo values. Before using SMARTPARK for a real parking facility, an administrator must edit each location and enter the correct real address and exact map coordinates. The map requires an internet connection to load OpenStreetMap tiles.

## 1. Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer (Python 3.11/3.12 recommended)
- Visual Studio Code (optional but useful)
- Google Chrome or another modern browser
- Internet connection for first-time Python package installation and map tiles

## 2. Extract and open

1. Download `SmartPark_Multi_Location_Complete.zip`.
2. Right-click the ZIP and select **Extract All**.
3. Open the extracted `SmartPark_Complete` folder in VS Code.
4. Do not open only the `templates` or `static` subfolder. Open the folder containing `app.py`.

## 3. First-time setup

Double-click `setup_windows.bat` inside `SmartPark_Complete`.

It creates a local `.venv` Python environment and installs Flask and OpenCV. Keep an internet connection available while installing. When the setup window reports completion, press a key to close it.

If Windows says Python is not found, install Python 3.10 or newer and select **Add Python to PATH** during installation. Then run `setup_windows.bat` again.

## 4. Start the website

Double-click `run_windows.bat`.

The project checks Python syntax and starts Flask on port 5000. Keep the black terminal window open while using the website.

Open the customer website:

- `http://127.0.0.1:5000/`

Open the customer parking-location selection page after login:

- `http://127.0.0.1:5000/parking`

Open the admin dashboard after admin login:

- `http://127.0.0.1:5000/admin`

## 5. Demo administrator login

- Email: `admin@smartpark.local`
- Password: `Admin@12345`

Change the demo admin password before using this application beyond a classroom demonstration. You can set a different password before the first database is created with the `SMARTPARK_ADMIN_PASSWORD` environment variable.

## 6. How multiple locations work

### Customer steps

1. Register or log in as a customer.
2. Open **Parking locations**.
3. Choose one of the location cards.
4. View the address and OpenStreetMap map pin.
5. View the slots at that location only.
6. Reserve an Available slot and continue to payment.
7. The booking, payment history and booking details show the selected location and slot.

Every slot row stores a `location_id`. A customer cannot reserve a slot from a different location through a modified form request; the server checks the slot and its location in the database.

### Administrator steps to add a new location

1. Log in with the admin account.
2. Click **Locations** in the top navigation, or click **Manage locations** on the admin dashboard.
3. Enter a location name and complete address.
4. Enter the map latitude and longitude in decimal format.
5. Choose how many spaces to create (1–100).
6. Click **Add location and create slots**.
7. The new location is created with its own slot codes, for example `L5-P-01`, `L5-P-02`, and so on.
8. Open the admin dashboard and select that location to manage its slots.

To find coordinates, open Google Maps or OpenStreetMap, find the actual parking entrance/area and right-click the exact point. Copy the two decimal coordinate values. Latitude must be between -90 and 90; longitude must be between -180 and 180.

### Edit or deactivate a location

1. Open **Locations** in the admin navigation.
2. Click **Edit** beside the required location.
3. Update its name, address, description or coordinates.
4. Clear **Show this location to customers** to hide it from new customer bookings. Existing bookings and payment history are retained.
5. Save the changes.

A location is deactivated, not deleted, so historical booking records remain connected to it.

## 7. Live slot statuses and time limit

- **Green – Available:** Customers can reserve the slot.
- **Yellow – Reserved:** A customer has an active booking or pending payment.
- **Red – Occupied:** An administrator has manually marked the space as occupied.
- **Dark red – Time Limit Exceeded:** The booking's expected exit time has passed.

The browser checks the selected location's status API every 10 seconds. When a booking or slot status changes in SQLite, the page reloads the current location board to show the new status.

Overdue confirmed bookings remain unavailable. The administrator must visually/check operationally confirm the vehicle has departed, then click **Confirm departure & release**. Pending UPI verification cannot be released from the overdue control until payment is resolved.

## 8. Payment behaviour

### PhonePe / UPI

1. Customer scans the included QR image with a UPI app and makes the payment independently.
2. Customer enters the 12-digit UTR in SMARTPARK.
3. SMARTPARK saves it as **Pending Verification**.
4. Admin checks the actual PhonePe transaction and only then clicks Verify or Reject.

A UTR entry is not proof of payment. SMARTPARK does not receive automatic confirmation from a static personal QR code. Never enter a UPI PIN or OTP into this website.

### Simulated card

This option is only for the college demonstration. Use the sample card shown on the payment page. No bank transaction occurs. The app does not save a card number, expiry date or CVV.

## 9. PhonePe QR image

The QR image is already included at:

`static/phonepe_qr.jpeg`

The payment template refers to this exact path. Do not rename the image unless you also update `templates/payment.html`.

## 10. Open on an Android phone using the same hotspot

1. Connect the laptop and phone to the same Wi-Fi network or phone hotspot.
2. Start SMARTPARK on the laptop and keep the terminal open.
3. On the laptop, open Command Prompt and run `ipconfig`.
4. Find the active Wi-Fi adapter's IPv4 Address (for example, `192.168.43.100`).
5. On the phone, open Chrome and enter `http://YOUR-IP-ADDRESS:5000/`.
6. If it does not open, allow Python through Windows Firewall on private networks and confirm both devices are on the same network.

The IP address can change when the hotspot reconnects. Use the current address shown by `ipconfig`, not the example above.

## 11. Database and legacy project migration

The SQLite database is stored at `instance/smartpark.db` by default. On the first start, SMARTPARK:

- Creates the `locations` table.
- Adds `location_id` to an older `parking_slots` table if it is missing.
- Attaches old slots to **Central Bengaluru Parking (Demo)** without changing their current status.
- Keeps existing bookings and payment rows.
- Adds the other sample locations and their spaces only when those slots are not already present.

Do not delete `instance/smartpark.db` if you need your existing customer, booking or payment data. To move your old project data, copy your existing database file to `SmartPark_Complete/instance/smartpark.db` before the first run of the updated project. Make a backup copy first.

## 12. Project structure

```text
SmartPark_Complete/
├── app.py
├── database.py
├── parking_slots.py
├── requirements.txt
├── setup_windows.bat
├── run_windows.bat
├── instance/                  # Created automatically; holds smartpark.db
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── login.html
│   ├── register.html
│   ├── parking_locations.html
│   ├── parking.html
│   ├── _parking_board.html
│   ├── booking.html
│   ├── payment.html
│   ├── payment_result.html
│   ├── payments.html
│   ├── admin_dashboard.html
│   ├── admin_locations.html
│   ├── admin_edit_location.html
│   ├── admin_payments.html
│   └── cv_demo.html
└── static/
    ├── css/style.css
    ├── js/app.js
    ├── images/                 # Slot/car status illustrations
    ├── phonepe_qr.jpeg
    └── uploads/
```

## 13. Troubleshooting

- **Port 5000 is already in use:** Close the other Flask project/terminal using port 5000, then run `run_windows.bat` again.
- **Map is blank:** Check internet access. The parking board and booking features still work without the map tiles.
- **No locations appear:** Log in as admin and check whether locations are active under **Locations**.
- **Wrong map pin:** Edit the location and correct its latitude and longitude.
- **Old bookings not visible:** Make sure the old `smartpark.db` was copied into this project's `instance` folder before starting the new app.
- **PhonePe QR is missing:** Confirm the image is named exactly `phonepe_qr.jpeg` inside the `static` folder.
- **Python package installation fails:** Confirm internet access, rerun `setup_windows.bat`, and read the first error shown in the terminal.

## 14. Important limitations

- Location details are seeded as demonstration examples and must be replaced with verified real facility details.
- OpenStreetMap is a map display; it does not automatically detect the customer's GPS location or guarantee that a parking lot is available.
- Slot status is database-driven. Actual vehicle detection requires a live camera/CCTV integration and calibrated detection zones; the OpenCV upload page is a demonstration, not an automatic live sensor.
- PhonePe static QR submissions require manual transaction verification.
- Card checkout is simulated and is not a real payment gateway.
- This is a local academic application, not a hardened production service. Use HTTPS, secure secrets, access controls, audit logs and a real payment provider before public deployment.
