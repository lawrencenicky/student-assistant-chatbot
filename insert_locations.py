import sqlite3
import os
from pathlib import Path

DB_PATH = os.environ.get("DATABASE_PATH", str(Path(__file__).resolve().parent / "students.db"))

def update_kabarak_locations():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # First, let's see what locations we currently have
    print("Current locations in database:")
    c.execute("SELECT id, name, latitude, longitude FROM locations")
    current_locations = c.fetchall()
    for loc in current_locations:
        print(f"  {loc}")
    
    # Update existing locations with CORRECT Kabarak University coordinates
    kabarak_locations = [
        # Update existing records
        ('Main Library', 'library', 'Central library with study spaces and computer labs', -0.3895, 36.0972, 'https://maps.google.com/?q=-0.3895,36.0972', 1),
        ('Main Cafeteria', 'cafeteria', 'Main dining hall and food court', -0.3905, 36.0978, 'https://maps.google.com/?q=-0.3905,36.0978', 2),
        ('LT1', 'lecture_theater', 'Main lecture theater - capacity 200 students', -0.3892, 36.0969, 'https://maps.google.com/?q=-0.3892,36.0969', 3),
        ('Administration Block', 'administration', 'Main administrative offices', -0.3890, 36.0975, 'https://maps.google.com/?q=-0.3890,36.0975', 4),
        
        # Add new Kabarak University buildings
        ('Science Complex', 'academic', 'School of Science & Technology departments', -0.3900, 36.0968, 'https://maps.google.com/?q=-0.3900,36.0968'),
        ('Lecture Theater Complex', 'lecture_theater', 'Main lecture theaters LT1, LT2, and LT3', -0.3892, 36.0969, 'https://maps.google.com/?q=-0.3892,36.0969'),
        ('School of Business & Economics', 'academic', 'Business School classrooms and offices', -0.3896, 36.0965, 'https://maps.google.com/?q=-0.3896,36.0965'),
        ('School of Education', 'academic', 'Education department offices and classrooms', -0.3898, 36.0970, 'https://maps.google.com/?q=-0.3898,36.0970'),
        ('ICT Center', 'academic', 'Computer labs and technology services', -0.3897, 36.0973, 'https://maps.google.com/?q=-0.3897,36.0973'),
        ('Student Center', 'student_services', 'Student affairs, counseling, and activities', -0.3893, 36.0978, 'https://maps.google.com/?q=-0.3893,36.0978'),
        ('Health Center', 'medical', 'University medical clinic', -0.3902, 36.0980, 'https://maps.google.com/?q=-0.3902,36.0980'),
        ('Sports Complex', 'sports', 'University gymnasium and sports facilities', -0.3910, 36.0982, 'https://maps.google.com/?q=-0.3910,36.0982'),
        ('Hostels - Male', 'residence', 'Male student residence halls', -0.3912, 36.0983, 'https://maps.google.com/?q=-0.3912,36.0983'),
        ('Hostels - Female', 'residence', 'Female student residence halls', -0.3914, 36.0984, 'https://maps.google.com/?q=-0.3914,36.0984'),
        ('University Chapel', 'chapel', 'Main university chapel for spiritual activities', -0.3891, 36.0976, 'https://maps.google.com/?q=-0.3891,36.0976')
    ]
    
    # Update existing locations (IDs 1-4)
    for name, type_, description, lat, lng, map_link, location_id in kabarak_locations[:4]:
        c.execute("""
            UPDATE locations SET 
            name = ?, 
            type = ?,
            description = ?,
            latitude = ?, 
            longitude = ?,
            map_link = ?
            WHERE id = ?
        """, (name, type_, description, lat, lng, map_link, location_id))
        print(f"Updated: {name}")
    
    # Add new locations (the rest)
    for name, type_, description, lat, lng, map_link in kabarak_locations[4:]:
        # Check if location already exists
        c.execute("SELECT id FROM locations WHERE name = ?", (name,))
        if not c.fetchone():
            c.execute("""
                INSERT INTO locations (name, type, description, latitude, longitude, map_link)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (name, type_, description, lat, lng, map_link))
            print(f"Added: {name}")
        else:
            print(f"Already exists: {name}")
    
    conn.commit()
    
    # Show final locations
    print("\nFinal locations in database:")
    c.execute("SELECT id, name, type, latitude, longitude FROM locations ORDER BY id")
    final_locations = c.fetchall()
    for loc in final_locations:
        print(f"  {loc}")
    
    conn.close()
    print(f"\n✅ Successfully updated {len(final_locations)} Kabarak University locations!")

if __name__ == "__main__":
    update_kabarak_locations()