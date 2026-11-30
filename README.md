# Student Assistant Chatbot

A web-based assistant for university students. Students sign in, upload their timetable, ask questions in a chat window, and find buildings on a campus map. Built with Flask and SQLite, with an optional Rasa NLU server for intent recognition. The campus data is set up for Kabarak University.

## Features

- **Accounts:** register and log in (passwords are hashed with Werkzeug).
- **Timetable upload:** upload a CSV, Excel (`.xlsx`/`.xls`) or Word (`.docx`) timetable. The app parses it into the database and the chatbot can answer questions about it.
- **Chat assistant:** a chat page that answers timetable and campus-location questions. It calls a Rasa server when one is running and otherwise falls back to database lookups.
- **Campus map and directions:** campus locations (library, lecture theatres, cafeteria, ICT centre, health centre and more) with map links.
- **Student records:** list and add students.

## Tech stack

Python, Flask, SQLite, pandas, python-docx, Rasa (NLU/dialogue, optional), HTML/CSS/JavaScript.

## Getting started

```bash
git clone https://github.com/lawrencenicky/student-assistant-chatbot.git
cd student-assistant-chatbot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

export SECRET_KEY="something-long-and-random"   # Windows: set SECRET_KEY=...
python app.py
```

For a production-style server such as Render, use:

```bash
gunicorn app:app
```

The app initializes its SQLite schema when the module is imported, including under Gunicorn. Set `SECRET_KEY` in the hosting provider's environment variables; never rely on the development fallback in a public deployment.

Open http://localhost:5000, register an account, and try uploading `sample_data/sample_timetable.csv` on the timetable page.

To load the full list of Kabarak campus locations, run `python insert_locations.py` once after the first start.

### Optional: run with Rasa

Rasa has heavy dependencies, so install it in its own environment:

```bash
pip install rasa
rasa train
rasa run --enable-api        # serves the REST webhook on port 5005
rasa run actions             # custom actions on port 5055
```

Then start `app.py` as above. The Flask app calls `http://localhost:5005/webhooks/rest/webhook`.

## Project structure

```
app.py               Flask app: auth, timetable upload, map, chat routing
templates/           HTML pages (login, chat, timetable, map, students)
data/                Rasa training data (NLU examples, stories, rules)
domain.yml           Rasa domain (intents, responses, actions)
config.yml           Rasa NLP pipeline and policies
actions/actions.py   Rasa custom actions
sample_data/         Example timetable for testing
```

## Known limitations and deployment notes

- Some Rasa custom actions in `actions/actions.py` query tables that do not match the current database schema, so the database-backed chat path in `app.py` is the one that works end to end today.
- Access control is basic: any logged-in user can view and add student records. Role-based access (student vs staff) is planned.
- SQLite is suitable for a demo; a production deployment should use PostgreSQL and a proper WSGI server.
- A Render free instance with temporary local storage is suitable for a demo only: SQLite data and uploaded timetable files may be lost after restarts or redeploys. Use persistent storage or a managed database for durable data.
- Automated tests for Flask routes and hosted demo screenshots are not yet included.
