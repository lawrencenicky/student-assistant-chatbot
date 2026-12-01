
import os
import re
import sqlite3
from datetime import datetime

import pandas as pd
import requests
from docx import Document
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, jsonify
)
from flask_wtf.csrf import CSRFProtect
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash

from campus_knowledge import conversation_answer, campus_answer


# --------------------------------------------------
# APPLICATION CONFIGURATION
# --------------------------------------------------

app = Flask(__name__)

APP_ENV = os.environ.get("APP_ENV", "development").lower()
SECRET_KEY = os.environ.get("SECRET_KEY")

if APP_ENV == "production" and not SECRET_KEY:
    raise RuntimeError("SECRET_KEY must be configured in production.")

app.config.update(
    SECRET_KEY=SECRET_KEY or os.urandom(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=(APP_ENV == "production"),
)

csrf = CSRFProtect(app)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DB_FILE = os.environ.get(
    "DATABASE_PATH",
    os.path.join(BASE_DIR, "students.db")
)

UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")

ALLOWED_EXTENSIONS = {"csv", "xlsx", "xls", "docx"}

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

RASA_SERVER_URL = os.environ.get("RASA_SERVER_URL")


os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def get_db_conn():
    conn = sqlite3.connect(DB_FILE)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db_conn()
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE,
            password TEXT,
            email TEXT,
            role TEXT NOT NULL DEFAULT 'student'
        )
    """)

    # Upgrade existing databases without deleting user accounts.
    c.execute("PRAGMA table_info(users)")
    columns = [column[1] for column in c.fetchall()]

    if "role" not in columns:
        c.execute("""
            ALTER TABLE users
            ADD COLUMN role TEXT NOT NULL DEFAULT 'student'
        """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS timetables (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            filename TEXT,
            file_path TEXT,
            upload_date TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS timetable_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timetable_id INTEGER,
            day TEXT,
            time TEXT,
            subject TEXT,
            room TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            type TEXT,
            description TEXT,
            latitude REAL,
            longitude REAL,
            map_link TEXT
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            course TEXT NOT NULL,
            year INTEGER NOT NULL,
            email TEXT NOT NULL
        )
    """)

    # Add sample locations only when the location table is empty.
    c.execute("SELECT COUNT(*) FROM locations")

    if c.fetchone()[0] == 0:
        locations = [
            (
                "Main Library",
                "library",
                "Central library with study spaces",
                -0.3896,
                36.0970,
                "https://maps.google.com/?q=-0.3896,36.0970"
            ),
            (
                "Science Complex",
                "academic",
                "Science laboratories",
                -0.3900,
                36.0975,
                "https://maps.google.com/?q=-0.3900,36.0975"
            ),
            (
                "Main Cafeteria",
                "cafeteria",
                "Main dining hall",
                -0.3905,
                36.0978,
                "https://maps.google.com/?q=-0.3905,36.0978"
            )
        ]

        c.executemany("""
            INSERT INTO locations
            (name, type, description, latitude, longitude, map_link)
            VALUES (?, ?, ?, ?, ?, ?)
        """, locations)


    conn.commit()
    conn.close()


init_db()


# --------------------------------------------------
# AUTHENTICATION HELPERS
# --------------------------------------------------

def logged_in():
    return "user_id" in session


def is_admin():
    if not logged_in():
        return False

    conn = get_db_conn()
    c = conn.cursor()

    c.execute(
        "SELECT role FROM users WHERE id = ?",
        (session["user_id"],)
    )

    row = c.fetchone()
    conn.close()

    return bool(row and row[0] == "admin")


def admin_required():
    if not logged_in():
        return redirect(url_for("login"))

    if not is_admin():
        flash("You do not have permission to access that section.", "error")
        return redirect(url_for("home"))

    return None


# --------------------------------------------------
# FILE HANDLING
# --------------------------------------------------

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def parse_timetable_file(file_path, filename):
    """Convert supported timetable files into timetable entries."""

    try:
        if filename.lower().endswith(".csv"):
            df = pd.read_csv(file_path)

        elif filename.lower().endswith((".xlsx", ".xls")):
            df = pd.read_excel(file_path)

        elif filename.lower().endswith(".docx"):
            document = Document(file_path)
            entries = []

            for table in document.tables:
                for row in table.rows[1:]:
                    cells = [cell.text.strip() for cell in row.cells]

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

        # Normalize column names.
        df.columns = [str(col).strip().lower() for col in df.columns]

        required = {"day", "time", "subject", "room"}

        if not required.issubset(set(df.columns)):
            print("Timetable is missing required columns:", required)
            return []

        entries = []

        for _, row in df.iterrows():
            values = {}

            for field in ["day", "time", "subject", "room"]:
                value = row[field]

                if pd.isna(value):
                    value = ""

                values[field] = str(value).strip()

            if any(values.values()):
                entries.append(values)

        return entries

    except Exception as error:
        print("Timetable parsing error:", error)
        return []


def save_timetable_entries(timetable_id, entries):
    conn = get_db_conn()
    c = conn.cursor()

    for entry in entries:
        c.execute("""
            INSERT INTO timetable_entries
            (timetable_id, day, time, subject, room)
            VALUES (?, ?, ?, ?, ?)
        """, (
            timetable_id,
            entry.get("day", ""),
            entry.get("time", ""),
            entry.get("subject", ""),
            entry.get("room", "")
        ))

    conn.commit()
    conn.close()


# --------------------------------------------------
# TIMETABLE CHATBOT
# --------------------------------------------------

def local_timetable_answer(user_message, user_id):
    """Answer timetable questions using the logged-in user's records."""
    message = user_message.lower()

    keywords = [
        "timetable", "schedule", "when", "class",
        "lecture", "subject", "what time", "next class"
    ]

    if not any(word in message for word in keywords):
        return None

    conn = get_db_conn()
    try:
        rows = conn.execute("""
            SELECT te.day, te.time, te.subject, te.room
            FROM timetable_entries te
            JOIN timetables t ON te.timetable_id = t.id
            WHERE t.user_id = ?
            ORDER BY te.day, te.time
        """, (user_id,)).fetchall()
    finally:
        conn.close()

    if not rows:
        return (
            "I couldn't find a timetable for your account. "
            "Please upload one on the Timetable page first."
        )

    ignored = {
        "timetable", "schedule", "when", "class", "classes",
        "lecture", "lectures", "subject", "subjects", "what",
        "time", "next", "my", "is", "the", "do", "i", "have",
        "on", "for", "show", "me", "today", "please"
    }
    words = {
        word for word in re.findall(r"\w+", message)
        if len(word) > 2 and word not in ignored
    }

    results = [
        row for row in rows
        if any(word in str(row[2]).lower() for word in words)
    ] if words else rows

    if words and not results:
        return "I couldn't find that subject in your uploaded timetable."

    response = "Here are the timetable entries I found:\n"
    for day, time, subject, room in results[:10]:
        response += f"- {day} | {time} | {subject} | Room: {room}\n"

    return response


# OPTIONAL RASA INTEGRATION
# --------------------------------------------------

def get_rasa_response(message, user_id):
    if not RASA_SERVER_URL:
        return None

    try:
        response = requests.post(
            RASA_SERVER_URL,
            json={
                "sender": str(user_id),
                "message": message
            },
            timeout=6
        )

        if response.status_code != 200:
            return None

        data = response.json()

        if not data:
            return None

        texts = [
            item["text"]
            for item in data
            if item.get("text")
        ]

        return texts if texts else None

    except requests.exceptions.RequestException as error:
        print("Rasa connection error:", error)
        return None


# --------------------------------------------------
# CHATBOT RESPONSE ROUTER
# --------------------------------------------------

def get_chatbot_response(user_message, user_id=None):
    if not user_id:
        return ["Please log in to use the chatbot."]

    if not user_message or not user_message.strip():
        return ["Please enter a question so I can help you."]

    # 1. Conversational questions.
    answer = conversation_answer(user_message)

    if answer:
        return [answer]

    # 2. Campus locations.
    conn = get_db_conn()
    c = conn.cursor()

    c.execute("""
        SELECT id, name, type, description,
               latitude, longitude, map_link
        FROM locations
    """)

    locations = c.fetchall()
    conn.close()

    answer = campus_answer(user_message, locations)

    if answer:
        return [answer]

    # 3. Timetable questions.
    answer = local_timetable_answer(user_message, user_id)

    if answer:
        return [answer]

    # 4. Optional Rasa service.
    rasa_answers = get_rasa_response(user_message, user_id)

    if rasa_answers:
        return rasa_answers

    # 5. Fallback.
    return [
        "I'm not sure how to answer that yet. "
        "You can ask me about registered campus locations "
        "or your uploaded timetable. Type 'help' to see what I can do."
    ]


# --------------------------------------------------
# GENERAL ROUTES
# --------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


# --------------------------------------------------
# REGISTRATION
# --------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        email = request.form.get("email", "").strip()

        if not username or not password or not email:
            flash("Please complete all registration fields.", "error")
            return redirect(url_for("register"))

        # Public registrations always receive the student role.
        role = "student"

        conn = get_db_conn()
        c = conn.cursor()

        try:
            c.execute("""
                INSERT INTO users (username, password, email, role)
                VALUES (?, ?, ?, ?)
            """, (
                username,
                generate_password_hash(password),
                email,
                role
            ))

            conn.commit()
            flash("Registration successful. Please log in.", "success")
            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            flash("That username is already registered.", "error")

        finally:
            conn.close()

    return render_template("register.html")


# --------------------------------------------------
# LOGIN AND LOGOUT
# --------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        conn = get_db_conn()
        c = conn.cursor()

        c.execute("""
            SELECT id, username, password, role
            FROM users
            WHERE username = ?
        """, (username,))

        user = c.fetchone()
        conn.close()

        if user and check_password_hash(user[2], password):
            session.clear()
            session["user_id"] = user[0]
            session["username"] = user[1]
            session["role"] = user[3]

            return redirect(url_for("home"))

        flash("Invalid username or password.", "error")

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.route("/home")
def home():
    if not logged_in():
        return redirect(url_for("login"))

    return render_template(
        "home.html",
        username=session.get("username"),
        role=session.get("role")
    )


# --------------------------------------------------
# CHATBOT
# --------------------------------------------------

@app.route("/chatbot", methods=["GET", "POST"])
def chatbot():
    if not logged_in():
        if request.method == "POST":
            return jsonify({
                "responses": ["Please log in to use the chatbot."]
            }), 401

        return redirect(url_for("login"))

    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        user_message = data.get("message", "")

        if not isinstance(user_message, str):
            return jsonify({
                "responses": ["Please enter a valid text message."]
            }), 400

        try:
            answers = get_chatbot_response(
                user_message,
                session["user_id"]
            )

            return jsonify({"responses": answers})

        except Exception as error:
            print("Chatbot error:", error)

            return jsonify({
                "responses": [
                    "Sorry, something went wrong while processing your question."
                ]
            }), 500

    return render_template("chatbot.html")


@app.route("/get", methods=["POST"])
def get_bot_response():
    if not logged_in():
        return jsonify({
            "response": "Please log in first."
        }), 401

    payload = request.get_json(silent=True) or {}

    message = payload.get("msg") or payload.get("message") or ""

    if not isinstance(message, str):
        return jsonify({
            "response": "Please enter a valid text message."
        }), 400

    answers = get_chatbot_response(
        message,
        session["user_id"]
    )

    return jsonify({
        "response": answers[0] if answers else "I'm not sure how to help."
    })


# --------------------------------------------------
# TIMETABLE
# --------------------------------------------------

@app.route("/timetable", methods=["GET", "POST"])
def timetable():
    if not logged_in():
        return redirect(url_for("login"))

    conn = get_db_conn()
    c = conn.cursor()

    if request.method == "POST":
        if "timetable_file" not in request.files:
            conn.close()
            flash("No file was selected.", "error")
            return redirect(url_for("timetable"))

        file = request.files["timetable_file"]

        if not file.filename:
            conn.close()
            flash("Please select a timetable file.", "error")
            return redirect(url_for("timetable"))

        if not allowed_file(file.filename):
            conn.close()
            flash("Unsupported file type.", "error")
            return redirect(url_for("timetable"))

        filename = secure_filename(file.filename)

        # Give each upload a unique filename.
        unique_filename = (
            f"{session['user_id']}_"
            f"{datetime.now().strftime('%Y%m%d%H%M%S%f')}_"
            f"{filename}"
        )

        file_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            unique_filename
        )

        file.save(file_path)

        entries = parse_timetable_file(file_path, unique_filename)

        if not entries:
            if os.path.exists(file_path):
                os.remove(file_path)

            conn.close()
            flash(
                "The file could not be parsed. "
                "Check that it has Day, Time, Subject and Room columns.",
                "error"
            )
            return redirect(url_for("timetable"))

        upload_date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        c.execute("""
            INSERT INTO timetables
            (user_id, filename, file_path, upload_date)
            VALUES (?, ?, ?, ?)
        """, (
            session["user_id"],
            filename,
            file_path,
            upload_date
        ))

        timetable_id = c.lastrowid

        conn.commit()
        conn.close()

        save_timetable_entries(timetable_id, entries)

        flash("Timetable uploaded and processed successfully.", "success")
        return redirect(url_for("timetable"))

    c.execute("""
        SELECT id, filename, upload_date
        FROM timetables
        WHERE user_id = ?
        ORDER BY id DESC
    """, (session["user_id"],))

    timetables = c.fetchall()

    c.execute("""
        SELECT te.day, te.time, te.subject, te.room
        FROM timetable_entries te
        JOIN timetables t ON te.timetable_id = t.id
        WHERE t.user_id = ?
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


@app.route("/timetable/delete/<int:timetable_id>", methods=["POST"])
def delete_timetable(timetable_id):
    if not logged_in():
        return redirect(url_for("login"))

    conn = get_db_conn()
    c = conn.cursor()

    c.execute("""
        SELECT id, file_path
        FROM timetables
        WHERE id = ? AND user_id = ?
    """, (timetable_id, session["user_id"]))

    timetable_record = c.fetchone()

    if not timetable_record:
        conn.close()
        flash("Timetable not found or you are not authorised.", "error")
        return redirect(url_for("timetable"))

    c.execute(
        "DELETE FROM timetable_entries WHERE timetable_id = ?",
        (timetable_id,)
    )

    c.execute(
        "DELETE FROM timetables WHERE id = ?",
        (timetable_id,)
    )

    conn.commit()
    conn.close()

    file_path = timetable_record[1]

    if file_path and os.path.exists(file_path):
        os.remove(file_path)

    flash("Timetable deleted successfully.", "success")
    return redirect(url_for("timetable"))


# --------------------------------------------------
# CAMPUS MAP
# --------------------------------------------------

@app.route("/campus_map")
def campus_map():
    if not logged_in():
        return redirect(url_for("login"))

    conn = get_db_conn()
    c = conn.cursor()

    c.execute("""
        SELECT id, name, type, description,
               latitude, longitude, map_link
        FROM locations
        ORDER BY name
    """)

    locations = c.fetchall()
    conn.close()

    return render_template(
        "campus_map.html",
        locations=locations,
        username=session.get("username")
    )


# --------------------------------------------------
# ADMIN-ONLY STUDENT MANAGEMENT
# --------------------------------------------------

@app.route("/students")
def students():
    access = admin_required()

    if access:
        return access

    conn = get_db_conn()
    c = conn.cursor()

    c.execute("""
        SELECT id, name, course, year, email
        FROM students
        ORDER BY name
    """)

    students_data = c.fetchall()
    conn.close()

    return render_template(
        "students.html",
        students=students_data,
        username=session.get("username")
    )


@app.route("/add_student", methods=["GET", "POST"])
def add_student():
    access = admin_required()

    if access:
        return access

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        course = request.form.get("course", "").strip()
        year = request.form.get("year", "").strip()
        email = request.form.get("email", "").strip()

        if not all([name, course, year, email]):
            flash("Please complete all fields.", "error")
            return redirect(url_for("add_student"))

        try:
            year_number = int(year)

            if year_number < 1 or year_number > 8:
                raise ValueError

        except ValueError:
            flash("Please enter a valid year of study.", "error")
            return redirect(url_for("add_student"))

        conn = get_db_conn()
        c = conn.cursor()

        c.execute("""
            INSERT INTO students (name, course, year, email)
            VALUES (?, ?, ?, ?)
        """, (name, course, year_number, email))

        conn.commit()
        conn.close()

        flash("Student record added successfully.", "success")
        return redirect(url_for("students"))

    return render_template(
        "add_student.html",
        username=session.get("username")
    )


# --------------------------------------------------
# APPLICATION START
# --------------------------------------------------

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=os.environ.get("FLASK_DEBUG") == "1"
    )
