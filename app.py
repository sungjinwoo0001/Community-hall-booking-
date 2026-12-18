from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
import os
import secrets
import smtplib
import sqlite3
import urllib.parse
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from chatbot import NEARBY_RADIUS_KM, attach_distances, fetch_live_nearby_halls, generate_chat_response

app = Flask(__name__)
app.secret_key = "change-this-secret-key"
DB_PATH = Path(__file__).with_name("community_halls.db")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "kishan.m8618@gmail.com")

HALLS = [
    ("Grand Community Hall", "Ponnampet", 500, 250, "Large events, weddings and receptions", "🏛️", 12.1489, 75.9394),
    ("Greenview Function Hall", "Gonikoppal", 300, 150, "Family functions, meetings and celebrations", "🌿", 12.1856, 75.9277),
    ("Harmony Mini Hall", "Virajpet", 120, 80, "Birthdays, workshops and small gatherings", "🎉", 12.1944, 75.8042),
    ("Civic Convention Centre", "Kushalnagar", 700, 400, "Conferences, cultural events and exhibitions", "🎤", 12.4602, 75.9600),
    # Mysore
    ("Sri Annayappa Community Hall", "Metagalli, Mysore", 300, 180, "Mid-sized family functions, birthdays, engagements and receptions", "🏛️", 12.3536, 76.6433),
    ("Chikkammaniketana Community Hall", "Gaganachumbi Road, Mysore", 250, 160, "Community get-togethers, naming ceremonies and neighborhood events", "🎊", 12.2889, 76.6431),
    ("Sridham Community Hall", "Jayanagar, Mysore", 200, 140, "Small-to-medium family gatherings, workshops and cultural programs", "🌿", 12.2836, 76.6347),
    ("Jaggesh Convention Hall", "Vijayanagar, Mysore", 600, 380, "Large receptions, weddings, conferences and civic celebrations", "🎤", 12.3324, 76.6122),
    ("Saa Raa Convention Hall", "Dattagalli, Mysore", 800, 480, "Spacious modern convention venue for grand weddings and exhibitions", "✨", 12.2817, 76.6114),
    # Bengaluru
    ("Ravindra Kalakshetra", "J.C. Road, Bengaluru", 850, 500, "Iconic cultural auditorium for plays, concerts and large public gatherings", "🎭", 12.9616, 77.5844),
    ("Chowdiah Memorial Hall", "Malleswaram, Bengaluru", 1000, 600, "Landmark violin-shaped auditorium for concerts, recitals and major events", "🎻", 13.0031, 77.5714),
    ("Bangalore Gayana Samaja", "Basavanagudi, Bengaluru", 450, 300, "Heritage community hall for classical arts, lectures and cultural events", "🎶", 12.9436, 77.5738),
    ("The Ideal Homes Community Hall", "Rajarajeshwari Nagar, Bengaluru", 250, 180, "Neighborhood community hall for birthdays, meetings and local functions", "🏡", 12.9279, 77.5155),
    ("KHM Community Hall", "RT Nagar, Bengaluru", 300, 220, "Mid-sized venue for family celebrations, parties and community meetups", "🎉", 13.0247, 77.5948),
    ("Sidhartha Convention Hall", "HSR Layout, Bengaluru", 650, 420, "Central convention space for weddings, receptions and large gatherings", "🏛️", 12.9121, 77.6446),
]

def _parse_coords(lat_val, lng_val):
    try:
        lat, lng = float(lat_val), float(lng_val)
        if -90 <= lat <= 90 and -180 <= lng <= 180:
            return lat, lng
    except (TypeError, ValueError):
        pass
    return None

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS halls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL, location TEXT NOT NULL,
                capacity INTEGER NOT NULL, price REAL NOT NULL,
                description TEXT NOT NULL, emoji TEXT NOT NULL,
                lat REAL, lng REAL
            )
        """)
        cols = {row["name"] for row in con.execute("PRAGMA table_info(halls)").fetchall()}
        for col in ("lat", "lng"):
            if col not in cols:
                con.execute(f"ALTER TABLE halls ADD COLUMN {col} REAL")
        con.execute("""
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                hall_id INTEGER NOT NULL, customer_name TEXT NOT NULL,
                email TEXT NOT NULL, phone TEXT NOT NULL,
                event_type TEXT NOT NULL, booking_date TEXT NOT NULL,
                start_time TEXT NOT NULL, end_time TEXT NOT NULL,
                guests INTEGER NOT NULL, notes TEXT,
                status TEXT NOT NULL DEFAULT 'Pending',
                action_token TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(hall_id) REFERENCES halls(id)
            )
        """)
        bcols = {row["name"] for row in con.execute("PRAGMA table_info(bookings)").fetchall()}
        if "action_token" not in bcols:
            con.execute("ALTER TABLE bookings ADD COLUMN action_token TEXT")
        existing = {
            (row["name"], row["location"])
            for row in con.execute("SELECT name, location FROM halls").fetchall()
        }
        missing = [hall for hall in HALLS if (hall[0], hall[1]) not in existing]
        if missing:
            con.executemany(
                "INSERT INTO halls(name,location,capacity,price,description,emoji,lat,lng) VALUES(?,?,?,?,?,?,?,?)",
                missing
            )
        con.executemany(
            "UPDATE halls SET lat=?, lng=? WHERE name=? AND location=? AND (lat IS NULL OR lng IS NULL)",
            [(h[6], h[7], h[0], h[1]) for h in HALLS]
        )

@app.route("/")
def home():
    location = request.args.get("location", "").strip()
    guests = request.args.get("guests", "").strip()
    date = request.args.get("date", "").strip()
    start_time = request.args.get("start_time", "").strip()
    hours = request.args.get("hours", "").strip()
    lat = request.args.get("lat", "").strip()
    lng = request.args.get("lng", "").strip()
    coords = _parse_coords(lat, lng)
    end_time = ""
    if start_time:
        try:
            s = datetime.strptime(start_time, "%H:%M")
            e = s + timedelta(hours=int(hours) if hours.isdigit() and int(hours) > 0 else 1)
            end_time = "23:59" if e.date() > s.date() else e.strftime("%H:%M")
            date = date or datetime.now().strftime("%Y-%m-%d")
        except ValueError:
            start_time = ""
    query, args = "SELECT * FROM halls WHERE 1=1", []
    if location:
        query += " AND location LIKE ?"
        args.append(f"%{location}%")
    if guests.isdigit():
        query += " AND capacity >= ?"
        args.append(int(guests))
    with db() as con:
        halls = [dict(r) for r in con.execute(query + " ORDER BY price", args).fetchall()]
        if coords:
            attach_distances(halls, coords)
            halls = [h for h in halls if h.get("distance_km") is not None and h["distance_km"] <= NEARBY_RADIUS_KM]
        if date:
            rows = con.execute("SELECT hall_id,start_time,end_time FROM bookings WHERE booking_date=? AND status!='Cancelled' ORDER BY start_time", (date,)).fetchall()
            for hall in halls:
                slots = [r for r in rows if r["hall_id"] == hall["id"]]
                hall["slots"] = [f"{r['start_time']}–{r['end_time']}" for r in slots]
                hall["booked"] = any(r["start_time"] < end_time and r["end_time"] > start_time for r in slots) if start_time else False
                hall["booked_mins"] = sum((datetime.strptime(r["end_time"], "%H:%M") - datetime.strptime(r["start_time"], "%H:%M")).seconds // 60 for r in slots)
            halls.sort(key=lambda x: (x["booked"], x["booked_mins"], x["price"]))
        elif coords and not location and not guests:
            seen = {h["name"].lower() for h in halls}
            halls.extend(h for h in fetch_live_nearby_halls(coords) if h["name"].lower() not in seen)
    return render_template("index.html", halls=halls, location=location, guests=guests, date=date, start_time=start_time, hours=hours, end_time=end_time, lat=lat if coords else "", lng=lng if coords else "", radius_km=NEARBY_RADIUS_KM)

@app.route("/hall/<int:hall_id>")
def hall_detail(hall_id):
    with db() as con:
        hall = con.execute("SELECT * FROM halls WHERE id=?", (hall_id,)).fetchone()
        if not hall:
            return "Hall not found", 404
        booked = con.execute("""
            SELECT booking_date,start_time,end_time FROM bookings
            WHERE hall_id=? AND status != 'Cancelled' ORDER BY booking_date, start_time
        """, (hall_id,)).fetchall()
    return render_template("hall.html", hall=hall, booked=booked)

def _notify_admin(booking_id: int, hall_name: str, data: dict, confirm_url: str, cancel_url: str) -> list[str]:
    """Send booking approval request to admin via Gmail SMTP if configured."""
    sent = []
    subject = f"HallSpace Booking #HS{booking_id:04d} - {hall_name}"
    body = (
        f"New Hall Booking Request (#HS{booking_id:04d})\n"
        f"Hall: {hall_name}\n"
        f"Customer: {data['customer_name']} ({data['phone']}, {data['email']})\n"
        f"Event: {data['event_type']} · {data['guests']} guests\n"
        f"Date & Time: {data['booking_date']} {data['start_time']}-{data['end_time']}\n\n"
        f"Confirm: {confirm_url}\n"
        f"Cancel: {cancel_url}"
    )

    gmail_user = os.environ.get("GMAIL_USER", "").strip()
    gmail_pass = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
    if gmail_user and gmail_pass:
        try:
            msg = EmailMessage()
            msg["Subject"], msg["From"], msg["To"] = subject, gmail_user, ADMIN_EMAIL
            msg.set_content(body)
            with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=8) as smtp:
                smtp.login(gmail_user, gmail_pass)
                smtp.send_message(msg)
            sent.append("Gmail")
        except Exception:
            pass
    return sent

@app.route("/book/<int:hall_id>", methods=["POST"])
def book(hall_id):
    data = {k: request.form.get(k, "").strip() for k in
            ["customer_name","email","phone","event_type","booking_date","start_time","end_time","guests","notes"]}
    required = ["customer_name","email","phone","event_type","booking_date","start_time","end_time","guests"]
    if any(not data[k] for k in required):
        flash("Please complete all required fields.", "error")
        return redirect(url_for("hall_detail", hall_id=hall_id))
    try:
        guests = int(data["guests"])
        start = datetime.strptime(data["start_time"], "%H:%M")
        end = datetime.strptime(data["end_time"], "%H:%M")
        event_date = datetime.strptime(data["booking_date"], "%Y-%m-%d").date()
        if guests < 1 or end <= start or event_date < datetime.now().date():
            raise ValueError()
    except ValueError:
        flash("Check the date, guest count and event time. End time must be after start time.", "error")
        return redirect(url_for("hall_detail", hall_id=hall_id))

    with db() as con:
        hall = con.execute("SELECT * FROM halls WHERE id=?", (hall_id,)).fetchone()
        if not hall:
            return "Hall not found", 404
        if guests > hall["capacity"]:
            flash(f"This hall can accommodate up to {hall['capacity']} guests.", "error")
            return redirect(url_for("hall_detail", hall_id=hall_id))
        conflict = con.execute("""
            SELECT id FROM bookings
            WHERE hall_id=? AND booking_date=? AND status != 'Cancelled'
            AND start_time < ? AND end_time > ?
        """, (hall_id, data["booking_date"], data["end_time"], data["start_time"])).fetchone()
        if conflict:
            flash("That time slot is already booked. Choose another time.", "error")
            return redirect(url_for("hall_detail", hall_id=hall_id))
        token = secrets.token_urlsafe(12)
        cur = con.execute("""
            INSERT INTO bookings(hall_id,customer_name,email,phone,event_type,booking_date,
            start_time,end_time,guests,notes,status,action_token,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?, 'Pending',?,?)
        """, (hall_id,data["customer_name"],data["email"],data["phone"],data["event_type"],
              data["booking_date"],data["start_time"],data["end_time"],guests,data["notes"],token,
              datetime.now().isoformat(timespec="seconds")))
        booking_id = cur.lastrowid
    confirm_url = url_for("booking_decision", booking_id=booking_id, decision="confirm", token=token, _external=True)
    cancel_url = url_for("booking_decision", booking_id=booking_id, decision="cancel", token=token, _external=True)
    sent = _notify_admin(booking_id, hall["name"], data, confirm_url, cancel_url)
    if sent:
        flash(f"Booking request sent to admin via {' & '.join(sent)}.", "success")
    return redirect(url_for("confirmation", booking_id=booking_id))

@app.route("/booking/<int:booking_id>")
def confirmation(booking_id):
    with db() as con:
        booking = con.execute("""
            SELECT b.*, h.name AS hall_name, h.location AS hall_location, h.price
            FROM bookings b JOIN halls h ON b.hall_id=h.id WHERE b.id=?
        """, (booking_id,)).fetchone()
    if not booking:
        return "Booking not found", 404
    token = booking["action_token"] or ""
    confirm_url = url_for("booking_decision", booking_id=booking_id, decision="confirm", token=token, _external=True)
    cancel_url = url_for("booking_decision", booking_id=booking_id, decision="cancel", token=token, _external=True)
    msg = (
        f"New HallSpace Booking #HS{booking_id:04d}\n"
        f"Hall: {booking['hall_name']}\nCustomer: {booking['customer_name']} ({booking['phone']})\n"
        f"Date: {booking['booking_date']} {booking['start_time']}-{booking['end_time']} ({booking['guests']} guests)\n"
        f"Confirm: {confirm_url}\nCancel: {cancel_url}"
    )
    gmail_url = f"https://mail.google.com/mail/?view=cm&to={ADMIN_EMAIL}&su={urllib.parse.quote(f'Confirm Booking #HS{booking_id:04d}')}&body={urllib.parse.quote(msg)}"
    return render_template("confirmation.html", booking=booking, gmail_url=gmail_url, admin_email=ADMIN_EMAIL)

@app.route("/booking/<int:booking_id>/<decision>/<token>")
def booking_decision(booking_id, decision, token):
    if decision not in ("confirm", "cancel"):
        return "Invalid action", 400
    with db() as con:
        booking = con.execute("SELECT id, action_token FROM bookings WHERE id=?", (booking_id,)).fetchone()
        if not booking or not booking["action_token"] or not secrets.compare_digest(booking["action_token"], token):
            return "Invalid or expired confirmation link", 403
        new_status = "Confirmed" if decision == "confirm" else "Cancelled"
        con.execute("UPDATE bookings SET status=? WHERE id=?", (new_status, booking_id))
    flash(f"Booking #HS{booking_id:04d} {new_status.lower()}.", "success")
    return redirect(url_for("confirmation", booking_id=booking_id))

@app.route("/my-bookings", methods=["GET", "POST"])
def my_bookings():
    results = []
    email = request.values.get("email", "").strip()
    if email:
        with db() as con:
            results = con.execute("""
                SELECT b.*,h.name AS hall_name,h.location AS hall_location
                FROM bookings b JOIN halls h ON b.hall_id=h.id
                WHERE lower(b.email)=lower(?) ORDER BY b.booking_date DESC,b.start_time
            """, (email,)).fetchall()
    return render_template("my_bookings.html", bookings=results, email=email)

@app.route("/admin")
def admin():
    with db() as con:
        bookings = con.execute("""
            SELECT b.*,h.name AS hall_name FROM bookings b
            JOIN halls h ON h.id=b.hall_id
            ORDER BY b.booking_date DESC,b.start_time
        """).fetchall()
        total = con.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
        confirmed = con.execute("SELECT COUNT(*) FROM bookings WHERE status='Confirmed'").fetchone()[0]
        halls = con.execute("SELECT COUNT(*) FROM halls").fetchone()[0]
    return render_template("admin.html", bookings=bookings, total=total, confirmed=confirmed, halls=halls)

@app.route("/admin/confirm/<int:booking_id>", methods=["POST"])
def confirm_booking(booking_id):
    with db() as con:
        con.execute("UPDATE bookings SET status='Confirmed' WHERE id=?", (booking_id,))
    flash("Booking confirmed.", "success")
    return redirect(url_for("admin"))

@app.route("/admin/cancel/<int:booking_id>", methods=["POST"])
def cancel_booking(booking_id):
    with db() as con:
        con.execute("UPDATE bookings SET status='Cancelled' WHERE id=?", (booking_id,))
    flash("Booking cancelled.", "success")
    return redirect(url_for("admin"))

@app.route("/api/chat", methods=["POST"])
def chat():
    payload = request.get_json(silent=True) or {}
    message = str(payload.get("message", "")).strip()
    history = payload.get("history") if isinstance(payload.get("history"), list) else []
    coords = _parse_coords(payload.get("lat"), payload.get("lng"))
    if not message:
        return jsonify({"error": "Please enter a message."}), 400
    with db() as con:
        return jsonify(generate_chat_response(con, message, history, user_coords=coords))

if __name__ == "__main__":
    init_db()
    if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
