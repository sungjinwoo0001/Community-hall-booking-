# HallSpace — Community Hall Booking Management System

A Flask + SQLite student project inspired by the discovery and booking flow of platforms such as BookMyShow. It is an original community-hall booking demo, not affiliated with BookMyShow.

## Features
- Browse community halls and filter by location or guest capacity
- View hall details, capacity and hourly price
- Book a hall by date and time
- Prevent overlapping reservations for the same hall
- Validate guest capacity and booking date/time
- Booking confirmation with a booking ID
- Find bookings using the email address
- Admin dashboard to view and cancel reservations
- SQLite database created automatically on first run

## Run locally
1. Install Python 3.10 or newer.
2. Open a terminal in this folder.
3. Create and activate a virtual environment (recommended).
4. Install dependencies:

   `pip install -r requirements.txt`

5. Start the website:

   `python app.py`

6. Open `http://127.0.0.1:5000` in your browser.

## Project structure
- `app.py` — Flask routes, validation and SQLite database logic
- `templates/` — HTML pages
- `static/style.css` — responsive styling
- `community_halls.db` — created automatically when the app starts

## Important demo limitations
- The admin page is not password protected.
- There is no online payment integration, email/SMS notification or real-time calendar.
- Sample hall data is included. Replace it with verified local venue data.
- Before public deployment, add authentication, CSRF protection, secure configuration, HTTPS, input validation and proper booking/payment workflows.
