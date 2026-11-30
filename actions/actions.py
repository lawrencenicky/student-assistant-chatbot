# actions.py
from typing import Any, Text, Dict, List
from rasa_sdk import Action, Tracker
from rasa_sdk.executor import CollectingDispatcher
import sqlite3

DB_PATH = "students.db"

# --- Helper function to query the DB ---
def query_db(query: str, params: tuple = ()):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(query, params)
    result = cursor.fetchall()
    conn.close()
    return result

# --- Custom Actions ---
class ActionGetTodayClasses(Action):
    def name(self) -> Text:
        return "action_get_today_classes"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        student_id = tracker.get_slot("student_id")
        if not student_id:
            dispatcher.utter_message(text="Please provide your student ID first.")
            return []

        # Example SQL query
        query = """
        SELECT class_name, start_time, end_time
        FROM timetable
        WHERE student_id = ? AND day = date('now','localtime')
        """
        classes = query_db(query, (student_id,))

        if classes:
            msg = "Today's classes:\n"
            msg += "\n".join([f"{c[0]}: {c[1]} - {c[2]}" for c in classes])
        else:
            msg = "No classes found for today."

        dispatcher.utter_message(text=msg)
        return []

class ActionGetTimetable(Action):
    def name(self) -> Text:
        return "action_get_timetable"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        student_id = tracker.get_slot("student_id")
        if not student_id:
            dispatcher.utter_message(text="Please provide your student ID first.")
            return []

        query = """
        SELECT day, class_name, start_time, end_time
        FROM timetable
        WHERE student_id = ?
        ORDER BY day, start_time
        """
        timetable = query_db(query, (student_id,))
        if timetable:
            msg = "Your weekly timetable:\n"
            msg += "\n".join([f"{c[0]}: {c[1]} {c[2]}-{c[3]}" for c in timetable])
        else:
            msg = "No timetable found."

        dispatcher.utter_message(text=msg)
        return []

# --- Other actions can follow the same pattern ---
class ActionGetClassLocation(Action):
    def name(self) -> Text:
        return "action_get_class_location"

    def run(self, dispatcher: CollectingDispatcher,
            tracker: Tracker,
            domain: Dict[Text, Any]) -> List[Dict[Text, Any]]:

        class_name = tracker.get_slot("class_name")
        if not class_name:
            dispatcher.utter_message(text="Please provide the class name.")
            return []

        query = "SELECT location FROM classes WHERE class_name=?"
        result = query_db(query, (class_name,))
        if result:
            dispatcher.utter_message(text=f"{class_name} is located at {result[0][0]}.")
        else:
            dispatcher.utter_message(text=f"No location found for {class_name}.")

        return []

# Add ActionGetFacilityInfo, ActionGetAssignments, ActionGetExams, ActionGetGrades, ActionGetFinancialInfo
# following the same structure.
