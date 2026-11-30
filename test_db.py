import sqlite3
import os
from pathlib import Path

DB_PATH = os.environ.get("DATABASE_PATH", str(Path(__file__).resolve().parent / "students.db"))

# Test database connection and data
conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

print("=== TIMETABLES TABLE ===")
cursor.execute("SELECT * FROM timetables")
timetables = cursor.fetchall()
print(f"Found {len(timetables)} timetables:")
for row in timetables:
    print(row)

print("\n=== TIMETABLE_ENTRIES TABLE ===")
cursor.execute("SELECT * FROM timetable_entries")
entries = cursor.fetchall()
print(f"Found {len(entries)} timetable entries:")
for row in entries:
    print(row)

print("\n=== LOCATIONS TABLE ===")
cursor.execute("SELECT * FROM locations")
locations = cursor.fetchall()
print(f"Found {len(locations)} locations:")
for row in locations:
    print(row)

conn.close()