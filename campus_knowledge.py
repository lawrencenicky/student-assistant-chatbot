import re


def normalize(text):
    """Normalize user messages for easier matching."""
    text = text.lower().strip()
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def conversation_answer(message):
    """Handle common conversational questions."""
    text = normalize(message)

    greetings = {
        "hi", "hello", "hey", "good morning",
        "good afternoon", "good evening"
    }

    if text in greetings or text.startswith(("hi ", "hello ", "hey ")):
        return "Hello! Welcome to Smart Campus. How can I help you today?"

    if any(phrase in text for phrase in [
        "thank you", "thanks", "much appreciated"
    ]):
        return "You're welcome! Let me know if you need anything else."

    if text in ["help", "what can you do", "what can you help me with"]:
        return (
            "I can help you with:\n"
            "- Finding registered campus locations\n"
            "- Checking your uploaded timetable\n"
            "- Finding information about available campus facilities\n"
            "Try asking: Where is the Main Library?"
        )

    if text in ["who are you", "what are you"]:
        return (
            "I'm Smart Campus, your campus assistant. "
            "I can help with campus locations and your timetable."
        )

    if text in ["how are you", "how are you doing"]:
        return "I'm ready to help! What would you like to know?"

    return None


def campus_answer(message, locations):
    """Answer questions using locations stored in the database."""
    text = normalize(message)

    aliases = {
        "main library": ["main library", "library", "study spaces"],
        "science complex": [
            "science complex", "science labs",
            "science laboratory", "laboratories"
        ],
        "main cafeteria": [
            "main cafeteria", "cafeteria", "canteen", "dining hall"
        ]
    }

    # Location database columns:
    # 0=id, 1=name, 2=type, 3=description,
    # 4=latitude, 5=longitude, 6=map_link

    if any(term in text for term in [
        "what facilities", "list locations",
        "available locations", "campus facilities"
    ]):
        if not locations:
            return "There are currently no campus locations in the database."

        names = "\n".join(
            f"- {location[1]}" for location in locations
        )
        return "These are the campus locations currently registered:\n" + names

    for location in locations:
        name = location[1]
        description = location[3] or "No additional description is available."

        possible_names = aliases.get(name.lower(), [name.lower()])

        if any(alias in text for alias in possible_names):
            return (
                f"{name}: {description}\n"
                "You can view its position on the "
                "[campus map](/campus_map)."
            )

    requested_location = any(term in text for term in [
        "where is", "where can i find", "location of",
        "directions to", "how do i get to", "take me to"
    ])

    if requested_location:
        available = ", ".join(location[1] for location in locations)

        if not available:
            return "There are currently no campus locations registered."

        return (
            "I couldn't find that location in my campus records. "
            f"The currently registered locations are: {available}. "
            "The location database needs to be updated with any missing buildings."
        )


    return None
