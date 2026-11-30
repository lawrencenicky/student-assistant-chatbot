# Student Assistant Chatbot

A Flask-based student assistant for timetable questions and campus navigation. The application includes student registration and login, timetable uploads, a campus map, directions, and student-record pages. A Rasa server can optionally be connected for additional intent handling; the built-in Flask/database response path works without Rasa.

## Features

- Student registration and login (passwords are hashed with Werkzeug).
- Upload timetable files in CSV, XLSX, XLS, or DOCX format and save parsed entries.
- Ask the chatbot questions about timetable entries and campus locations.
- View campus locations and map links.
- View and add student records.
- Optional Rasa integration for additional NLU/dialogue handling.

## Run locally

Use Python 3.10 or 3.11.

```bash
git clone https://github.com/lawrencenicky/student-assistant-chatbot.git
cd student-assistant-chatbot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export SECRET_KEY="replace-with-a-long-random-value"  # Windows: set SECRET_KEY=...
python app.py
```

Open http://localhost:5000 and register an account. The database schema is initialized automatically when the Flask app is imported or started, including when served by Gunicorn. The app creates `students.db` in the project directory unless `DATABASE_PATH` is set.

A sample timetable is in `sample_data/sample_timetable.csv`. To load the expanded Kabarak campus location list, run `python insert_locations.py` after the first app start.

## Deploy on Render

Create a **Web Service** from this repository. Use the repository root as the Root Directory (leave it blank).

- **Build command:** `pip install -r requirements.txt`
- **Start command:** `gunicorn app:app`
- **Environment variable:** `SECRET_KEY` = a long, randomly generated secret.
- **Optional environment variable:** `RASA_SERVER_URL` = the URL of a separately hosted Rasa REST webhook. Leave unset to disable the optional Rasa call; the built-in Flask/database response path will continue to work.

The app uses SQLite and stores uploaded timetables in `uploads/`. A free Render instance without a persistent disk has ephemeral local storage: accounts, timetable records, and uploaded files may be lost when the service restarts or redeploys. Treat this as a demo deployment, not durable student-data storage. For durable use, migrate to a managed database and persistent file storage.

## Optional Rasa setup

Rasa is not required to run the Flask application. If you choose to run it separately, install a compatible Rasa version in its own environment, train the model, and set `RASA_SERVER_URL` to the REST webhook URL. The custom actions in `actions/actions.py` currently refer to table/column names that do not match the Flask app's SQLite schema, so those actions need alignment before relying on them.

## Project structure

```text
app.py                 Flask application
actions/               Optional Rasa custom actions
data/                  Rasa NLU examples, stories, and rules
templates/             HTML templates and static CSS
sample_data/           Example timetable CSV
insert_locations.py    Seed expanded campus location data
requirements.txt       Python dependencies, including Gunicorn
```

## Current limitations

- SQLite and local uploads are suitable for a demo only unless persistent storage is configured.
- Student records are visible to any logged-in user; role-based permissions are not implemented.
- The optional Rasa custom actions need to be reconciled with the current database schema.
- Automated Flask route tests are not yet included.

## Upload status

The deployment-ready project archive was prepared separately. Ensure the complete application files from that archive are added to the repository root before creating a Render service; this repository currently contains the initial setup files only.
