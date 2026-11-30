# app.py
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
import sqlite3
import os
import json
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
import pandas as pd
from docx import Document
from datetime import datetime
import requests

# ---------------- APP SETUP ----------------
app = Flask(__name__)
# Set SECRET_KEY in your environment for any real deployment.
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")

# Resolve writable paths relative to this file, not the process working directory.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Rasa endpoint (optional)
RASA_SERVER_URL = os.environ.get("RASA_SERVER_URL")

UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
ALLOWED_EXTENSIONS = {"csv", "xlsx", "xls", "docx"}
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB upload limit
os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ---------------- DATABASE ----------------
DB_FILE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "students.db"))

def get_db_conn():
    return sqlite3.connect(DB_FILE)

def init_db():
    conn = get_db_conn()
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS users
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT UNIQUE, password TEXT, email TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS timetables
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, filename TEXT, file_path TEXT, upload_date TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS timetable_entries
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, timetable_id INTEGER, day TEXT, time TEXT, subject TEXT, room TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS locations
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  name TEXT, type TEXT, description TEXT, latitude REAL, longitude REAL, map_link TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS students
                 (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, course TEXT NOT NULL, year INTEGER NOT NULL, email TEXT NOT NULL)''')

    # seed sample locations if empty
    c.execute("SELECT COUNT(*) FROM locations")
    if c.fetchone()[0] == 0:
        locations = [
            ('Main Library', 'library', 'Central library with study spaces', -0.3896, 36.0970, 'https://maps.google.com/?q=-0.3896,36.0970'),
            ('Science Complex', 'academic', 'Science laboratories', -0.3900, 36.0975, 'https://maps.google.com/?q=-0.3900,36.0975'),
            ('Main Cafeteria', 'cafeteria', 'Main dining hall', -0.3905, 36.0978, 'https://maps.google.com/?q=-0.3905,36.0978'),
        ]
        c.executemany("INSERT INTO locations (name,type,description,latitude,longitude,map_link) VALUES (?, ?, ?, ?, ?, ?)", locations)

    conn.commit()
    conn.close()


# Initialize the schema during import so WSGI servers such as Gunicorn are ready.
init_db()

# ---------------- HELPERS ----------------
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def parse_timetable_file(file_path, filename):
    """
    Parse CSV/XLSX/DOCX timetable into a list of dicts:
    [{ 'day': ..., 'time': ..., 'subject': ..., 'room': ... }, ...]
    Accepts files with columns named Day/Time/Subject/Room (case-insensitive)
    or Word tables with that structure.
    """
    try:
        if filename.lower().endswith(".csv"):
            df = pd.read_csv(file_path)
        elif filename.lower().endswith((".xlsx", ".xls")):
            df = pd.read_excel(file_path)
        elif filename.lower().endswith(".docx"):
            doc = Document(file_path)
            entries = []
            for table in doc.tables:
                # assume first row is header
                for row in table.rows[1:]:
                    cells = [cell.text.strip() for cell in row.cells]
                    # guard if row has fewer than 4 cells
                    if len(cells) >= 4:
                        entries.append({
                            "day": cells[0],
                            "time": cells[1],
                            "subject": cells[2],
                            "room": cells[3]
                        })
            return entries
        else:
            return []

        # normalize columns
        entries = []
        for _, row in df.iterrows():
            day = row.get("Day") or row.get("DAY") or row.get("day") or ""
            time = row.get("Time") or row.get("TIME") or row.get("time") or ""
            subject = row.get("Subject") or row.get("SUBJECT") or row.get("subject") or ""
            room = row.get("Room") or row.get("ROOM") or row.get("room") or ""
            entries.append({
                "day": str(day).strip(),
                "time": str(time).strip(),
                "subject": str(subject).strip(),
                "room": str(room).strip()
            })
        return entries
    except Exception as e:
        print("Error parsing timetable:", e)
        return []

def save_timetable_entries(timetable_id, entries):
    conn = get_db_conn()
    c = conn.cursor()
    for e in entries:
        c.execute("""
            INSERT INTO timetable_entries (timetable_id, day, time, subject, room)
            VALUES (?, ?, ?, ?, ?)
        """, (timetable_id, e.get("day",""), e.get("time",""), e.get("subject",""), e.get("room","")))
    conn.commit()
    conn.close()


# ---------------- RASA INTEGRATION ----------------
def get_rasa_response(message, user_id):
    """
    Returns a list of textual responses from Rasa or None if unavailable.
    """
    if not RASA_SERVER_URL:
        return None
    try:
        resp = requests.post(RASA_SERVER_URL, json={"sender": str(user_id), "message": message}, timeout=6)
        if resp.status_code == 200:
            data = resp.json()
            if not data:
                return None
            texts = []
            for item in data:
                # Rasa REST webhook can return 'text' or 'image' etc. We take 'text' if present.
                if "text" in item and item["text"]:
                    texts.append(item["text"])
            return texts if texts else None
        else:
            print("Rasa API returned", resp.status_code)
            return None
    except requests.exceptions.RequestException as e:
        print("Rasa connection error:", e)
        return None


def local_timetable_answer(user_message, user_id):
    """
    If user asks about timetable we search the timetable_entries and return a text answer.
    This is a simple keyword-based approach.
    """
    keywords = ["timetable", "schedule", "when", "class", "lecture", "subject", "what time"]
    if not any(k in user_message.lower() for k in keywords):
        return None

    conn = get_db_conn()
    c = conn.cursor()
    # find timetable_entries for this user
    c.execute("""SELECT te.day, te.time, te.subject, te.room
                 FROM timetable_entries te
                 JOIN timetables t ON te.timetable_id = t.id
                 WHERE t.user_id = ?""", (user_id,))
    rows = c.fetchall()
    conn.close()
    if not rows:
        return "I couldn't find a timetable for you. Please upload one on the timetable page."

    # If a subject/course name is in the message, filter by that
    words = set(w.lower() for w in user_message.split())
    filtered = []
    for day, time, subject, room in rows:
        # simple containment check
        if any(w in str(subject).lower() for w in words):
            filtered.append((day, time, subject, room))
    if not filtered and any(w in user_message.lower() for w in ["today", "now", "today's", "tonight"]):
        # optionally could filter by current weekday
        filtered = rows

    results = filtered if filtered else rows

    # compose a compact response (top 6 entries to avoid huge text)
    resp = "📅 Here are your timetable entries:\n"
    for day, time, subject, room in results[:10]:
        resp += f"- {day} | {time} → {subject} ({room})\n"
    return resp

def local_location_answer(user_message):
    """
    Returns location info with clickable link to the internal campus map page.
    """
    conn = get_db_conn()
    c = conn.cursor()
    c.execute("SELECT name, type, description FROM locations")
    locations = c.fetchall()
    conn.close()

    for name, type_, desc in locations:
        if name.lower() in user_message.lower():
            return f"{name} ({type_}): {desc}. <a href='/campus_map' target='_blank'>View on campus map</a>"
    
    # fuzzy search by type
    for name, type_, desc in locations:
        if type_ and type_.lower() in user_message.lower():
            return f"{name} ({type_}): {desc}. <a href='/campus_map' target='_blank'>View on campus map</a>"

    return None


def get_chatbot_response(user_message, user_id=None):
    """
    Master router for chatbot messages:
    1) If user asks timetable questions -> local timetable answer
    2) If user asks location questions -> local location answer
    3) Otherwise try Rasa (if running)
    4) If Rasa fails -> generic fallback
    Always return a list of strings.
    """
    if not user_id:
        return ["Please log in to use the chatbot."]

    # 1) timetable intent detection (local)
    tt_ans = local_timetable_answer(user_message, user_id)
    if tt_ans:
        return [tt_ans]

    # 2) location question
    loc_ans = local_location_answer(user_message)
    if loc_ans:
        return [loc_ans]

    # 3) try Rasa
    rasa_resp = get_rasa_response(user_message, user_id)
    if rasa_resp:
        return rasa_resp

    # 4) fallback
    return ["Sorry — I couldn't find that. You can ask about your timetable or campus locations."]


# ---------------- ROUTES ----------------
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/test_page")
def test_page():
    return "<h1>Template is visible</h1>"

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        email = request.form.get("email", "").strip()
        if not username or not password:
            flash("Please provide username and password", "error")
            return redirect(url_for("register"))
        conn = get_db_conn()
        c = conn.cursor()
        try:
            c.execute("INSERT INTO users (username,password,email) VALUES (?, ?, ?)", (username, generate_password_hash(password), email))
            conn.commit()
            flash("Registered! Please login.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Username already exists", "error")
        finally:
            conn.close()
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("SELECT id, username, password FROM users WHERE username=?", (username,))
        row = c.fetchone()
        user = row if row and check_password_hash(row[2], password) else None
        conn.close()
        if user:
            session["user_id"] = user[0]
            session["username"] = user[1]
            return redirect(url_for("home"))
        flash("Invalid credentials", "error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/home")
def home():
    if "user_id" not in session:
        return redirect(url_for("login"))
    return render_template("home.html", username=session.get("username"))

@app.route("/chatbot", methods=["GET", "POST"])
def chatbot():
    if "user_id" not in session:
        return redirect(url_for("login"))
    if request.method == "POST":
        data = request.get_json() or {}
        user_msg = data.get("message", "")
        try:
            answers = get_chatbot_response(user_msg, session["user_id"])
            return jsonify({"responses": answers})
        except Exception as e:
            print("Chatbot error:", e)
            return jsonify({"responses": ["Sorry, something went wrong."]})
    return render_template("chatbot.html")

@app.route("/get", methods=["POST"])
def get_bot_response():
    # alternate AJAX endpoint used by some templates
    if "user_id" not in session:
        return jsonify({"response": "Please log in first"})
    payload = request.get_json() or {}
    msg = payload.get("msg") or payload.get("message") or ""
    answers = get_chatbot_response(msg, session["user_id"])
    return jsonify({"response": answers[0] if answers else "I'm not sure how to help with that."})

@app.route("/timetable", methods=["GET", "POST"])
def timetable():
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_conn()
    c = conn.cursor()

    if request.method == "POST":
        if "timetable_file" not in request.files:
            flash("No file part", "error")
            return redirect(request.url)

        file = request.files["timetable_file"]
        if file.filename == "":
            flash("No file selected", "error")
            return redirect(request.url)

        if file and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            file_path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
            file.save(file_path)

            upload_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            c.execute(
                "INSERT INTO timetables (user_id, filename, file_path, upload_date) VALUES (?, ?, ?, ?)",
                (session["user_id"], filename, file_path, upload_date)
            )
            timetable_id = c.lastrowid
            conn.commit()

            entries = parse_timetable_file(file_path, filename)
            if entries:
                save_timetable_entries(timetable_id, entries)

            flash("Timetable uploaded and parsed.", "success")
        else:
            flash("Invalid file type", "error")

        return redirect(url_for("timetable"))

    # fetch uploaded files
    c.execute("SELECT id, filename, upload_date FROM timetables WHERE user_id=?", (session["user_id"],))
    timetables = c.fetchall()

    # fetch parsed entries
   # fetch parsed entries for this user's timetable(s)
    c.execute("""
    SELECT te.day, te.time, te.subject, te.room
    FROM timetable_entries te
    JOIN timetables t ON te.timetable_id = t.id
    WHERE t.user_id=?
    ORDER BY te.day, te.time
""", (session["user_id"],))
    entries = c.fetchall()


    conn.close()

    return render_template(
        "timetable.html",
        timetables=timetables,
        entries=entries,
        username=session.get("username")
    )
@app.route("/campus_map")
def campus_map():
    if "user_id" not in session:
        return redirect(url_for("login"))
    conn = get_db_conn()
    c = conn.cursor()
    c.execute("SELECT id, name, type, description, latitude, longitude, map_link FROM locations")
    locations = c.fetchall()
    conn.close()
    return render_template("campus_map.html", locations=locations, username=session.get("username"))

@app.route("/students")
def students():
    if "user_id" not in session:
        return redirect(url_for("login"))
    conn = get_db_conn()
    c = conn.cursor()
    c.execute("SELECT id, name, course, year, email FROM students")
    students_data = c.fetchall()
    conn.close()
    return render_template("students.html", students=students_data, username=session.get("username"))

@app.route("/add_student", methods=["GET", "POST"])
def add_student():
    if "user_id" not in session:
        return redirect(url_for("login"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        course = request.form.get("course", "").strip()
        year = request.form.get("year", "").strip()
        email = request.form.get("email", "").strip()
        if not (name and course and year and email):
            flash("Fill all fields", "error")
            return redirect(url_for("add_student"))
        conn = get_db_conn()
        c = conn.cursor()
        c.execute("INSERT INTO students (name, course, year, email) VALUES (?, ?, ?, ?)",
                  (name, course, int(year), email))
        conn.commit()
        conn.close()
        flash("Student added", "success")
        return redirect(url_for("students"))
    return render_template("add_student.html", username=session.get("username"))

@app.route("/timetable/delete/<int:timetable_id>", methods=["POST", "GET"])
def delete_timetable(timetable_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_db_conn()
    c = conn.cursor()

    # make sure this timetable belongs to the logged-in user
    c.execute("SELECT id FROM timetables WHERE id=? AND user_id=?", (timetable_id, session["user_id"]))
    timetable = c.fetchone()
    if timetable:
        # delete entries first
        c.execute("DELETE FROM timetable_entries WHERE timetable_id=?", (timetable_id,))
        # delete the timetable
        c.execute("DELETE FROM timetables WHERE id=?", (timetable_id,))
        conn.commit()
        flash("Timetable deleted successfully.", "success")
    else:
        flash("Timetable not found or not authorized.", "error")

    conn.close()
    return redirect(url_for("timetable"))

# ----------------- START -----------------
if __name__ == "__main__":
    # Debug mode is off unless FLASK_DEBUG=1 is set.
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5000)
