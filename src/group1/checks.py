# GROUP 1: NEW FILE
"""Rules that check and fix the roles the LLM read from an answer, before anything is saved.

A 3B model makes some mistakes in the same way every time, so they are fixed with rules:

- times: the LLM only copies the time words, and time_words.py turns them into HH:MM
- durations: "two hours" is not 2 minutes, and a duration the user did not say is removed
- people: people go in with_whom and not in with_what, one person per value
- copies: values the LLM copied from the examples in the prompt are removed
"""
import json
import re
from datetime import datetime

from group1.time_words import spoken_to_clock, has_clock_time
from src.cltl.demo_chatbot.day_interviewer import NOT_OTHERS, load_example_days, get_events

# words that show a value is a person, not a thing
PEOPLE_WORDS = {"friend", "friends", "mother", "father", "mom", "mum", "dad", "parents", "sister", "brother",
                "students", "student", "colleague", "colleagues", "lecturer", "teacher", "flatmate", "roommate",
                "boyfriend", "girlfriend", "wife", "husband", "people", "family", "dr.", "dr", "mr", "mrs", "ms",
                "instructor", "boss", "manager", "classmates", "team", "everyone", "partner", "kids", "children"}
# ways to say nobody else that are not in NOT_OTHERS of the course
NOT_OTHERS_TOO = {"me", "i", "just me", "only me", "no one else", "nobody else"}
DURATION_WORDS = re.compile(r"\b(minutes?|mins?|hours?|hrs?|until|till|til|to|an hour|half an hour|all (?:day|morning|"
                            r"afternoon|evening)|the whole)\b|\d+\s*-\s*\d+")
NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10,
           "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45}
LABEL_STOPWORDS = {"a", "an", "the", "of", "with", "and", "to", "at", "in", "on", "for", "his", "her", "my", "their",
                   "about", "other", "some", "s"}


def check_answer(found, utterance, reference, said, example_words, example_where):
    """All the rules, in this order, on what the LLM found in one answer."""
    fix_hours(found, utterance)
    fix_times(found, utterance)
    fix_spoken_times(found, utterance, reference)
    remove_copied_values(found, said, example_words)
    remove_made_up_durations(found, utterance)
    remove_copied_example(found, example_where)


def found_events(found):
    """The current update and the new events of one answer."""
    return [event for event in [found.get("current_update")] + list(found.get("new_events") or [])
            if isinstance(event, dict)]


## Times
def to_clock(time_text):
    """The 'HH:MM' time of a text such as '8:30', '10:26 AM', '2 pm', '14.30' or '9', or None for anything else,
    e.g. 'now'."""
    if time_text is None:
        return None
    text = str(time_text).strip().lower().replace(".", ":")
    match = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a:m:|p:m:)?", text)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    if match.group(3) and match.group(3).startswith("p") and hour < 12:
        hour += 12
    if match.group(3) and match.group(3).startswith("a") and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def fix_times(found, utterance):
    """Puts the start times in the HH:MM format. The LLM gives "00:00" when it does not know, so that only stays if
    the user talked about midnight, and "right now" becomes the time on the clock."""
    text = utterance.lower()
    now = re.search(r"\b(right now|now|at the moment|currently)\b", text)
    for event in found_events(found):
        event["start_time"] = to_clock(event.get("start_time"))
        if event["start_time"] == "00:00" and "midnight" not in text and "12" not in text:
            event["start_time"] = None
        if now and not event.get("start_time"):
            event["start_time"] = datetime.now().strftime("%H:%M")
            now = None  # only the first activity happens "now"


def fix_spoken_times(found, utterance, reference=None):
    """Takes the start times from the words of the user instead of the LLM:
    - if the LLM copied the time words, e.g. "ten to four", they are read with time_words.py
    - if there are no time words but there is one clock time in the answer, that one is taken
    - if there is no clock time in the answer at all, the LLM made it up and the start time is removed
    The activities of one answer are in order, so each one is the reference for am or pm of the next."""
    parts = [part for part in re.split(r"[.,;!?]| and | then ", utterance.lower()) if has_clock_time(part)]
    events = found_events(found)
    for event in events:
        cues = f"{event.get('event_label') or ''} {event.get('description') or ''}"
        words = (event.get("start_words") or "").strip()
        clock = None
        if words and not re.match(r"(until|till|til|to)\b", words.lower()):
            clock = spoken_to_clock(words, cues, reference)
        # only with one activity in the answer, otherwise "Lunch started at 12" also gave the shopping 12:00
        if clock is None and event.get("start_time") and len(parts) == 1 and len(events) == 1:
            clock = spoken_to_clock(parts[0], cues, reference)
        if clock is None and event.get("start_time") and not has_clock_time(utterance):
            event["start_time"] = None  # made up
        if clock is None and len(events) > 1 and not words:
            event["start_time"] = None  # several activities and no time words for this one, so the agent asks
        if clock is not None:
            event["start_time"] = clock
        if event.get("start_time"):
            reference = event["start_time"]


## Durations
def fix_hours(found, utterance):
    """The LLM often gives 2 for "two hours", so if the user talked about hours, small numbers are hours."""
    if not re.search(r"\bhours?\b", utterance.lower()):
        return
    for event in found_events(found):
        if isinstance(event.get("how_long"), (int, float)) and 0 < event["how_long"] <= 12:
            event["how_long"] = int(event["how_long"] * 60)


def remove_made_up_durations(found, utterance):
    """The LLM also fills how_long when the user did not say it. Without duration words in the answer it is left
    empty, and make_day takes it from the gap to the next event."""
    if DURATION_WORDS.search(utterance.lower()):
        return
    for event in found_events(found):
        event["how_long"] = None


def find_minutes(utterance):
    """The duration in minutes in an answer such as 'about an hour', 'half an hour', '20 minutes' or '2 hours', or
    None. Used when the agent asked how long and the LLM missed it."""
    text = utterance.lower()
    if "half an hour" in text or ("half hour" in text and "and a half" not in text):
        return 30
    if "quarter of an hour" in text:
        return 15
    match = re.search(r"\b(\d+|" + "|".join(NUMBERS) + r")\s*(?:and a half\s*)?(hours?|hrs?|minutes?|mins?)\b", text)
    if not match:
        return None
    number = int(match.group(1)) if match.group(1).isdigit() else NUMBERS[match.group(1)]
    minutes = number * 60 if match.group(2).startswith("h") else number
    if "and a half" in match.group(0):
        minutes += 30
    return minutes


## People
def split_people(values):
    """One person per value, e.g. ["Jonas", "Mila"] for ["Jonas and Mila"] and ["her mother", "her father"] for
    ["her mother and father"]."""
    people = []
    for value in values:
        parts = [part.strip() for part in re.split(r",\s*|\s+and\s+|\s*&\s*", str(value)) if part.strip()]
        possessive = re.match(r"(her|his|my|their)\s", parts[0].lower()) if parts else None
        for index, part in enumerate(parts):
            if index > 0 and possessive and part[0].islower() and not re.match(r"(her|his|my|their)\s", part):
                part = f"{possessive.group(1)} {part}"
            people.append(part)
    return people


def is_person(value, people):
    """True if the value is a person: a word for people or a name from people, the known with_whom values in lower
    case. Compared word by word, so "pen" is not "Penelope"."""
    words = set(re.findall(r"[a-z.]+", str(value).lower()))
    names = {word for person in people for word in re.findall(r"[a-z.]+", person)} - {"her", "his", "my", "their",
                                                                                    "the", "a", "an", "other"}
    return bool(words & PEOPLE_WORDS) or bool(words & names)


def not_others(user_name):
    """The ways to say nobody else, and the user. None of them is someone the user was with."""
    return NOT_OTHERS | NOT_OTHERS_TOO | {user_name.lower()}


## Copies from the prompt
def content_words(text):
    """The words of a text in lower case, without words such as "the", "with" or "my"."""
    return {word for word in re.findall(r"[a-z0-9]+", str(text).lower()) if word not in LABEL_STOPWORDS}


def get_example_words(examples_folder):
    """The words for people in the example days of the course, e.g. "neighbour", "granddaughter" or "gerda". Only
    people, since label words are often a fair paraphrase, e.g. "calling parents" for "my mother and father"."""
    words = set()
    try:
        for day in load_example_days(examples_folder):
            for event in get_events(day):
                people = event.get("with_whom")
                for person in people if isinstance(people, list) else []:
                    words |= content_words(person)
    except Exception as e:
        print("Could not read the example days:", e)
    # words that are not about a person, e.g. from "care home", "from secondary school" or "development team"
    return words - {"day", "home", "from", "care", "development", "team", "new", "many", "regular", "six", "two",
                    "school", "secondary", "restaurant", "staff", "kitchen", "manager", "sales"}


def was_said(word, said):
    """True if the user said the word. The first 4 letters are enough, e.g. 'neighbour' in 'my neighbours'."""
    return re.search(r"\b" + re.escape(word[:4]), said) is not None


def remove_copied_values(found, said, example_words):
    """Removes the people and label words from the example days that the user never said, since the LLM copied
    them. E.g. "the neighbour" is removed and "coffee with the neighbour" becomes "coffee"."""
    for event in found_events(found):
        copied = lambda word: word in example_words and not was_said(word, said)
        event["with_whom"] = [person for person in event.get("with_whom") or []
                              if not any(copied(word) for word in content_words(person))]
        label = event.get("event_label") or ""
        if any(copied(word) for word in content_words(label)):
            kept = [word for word in re.findall(r"[\w']+", label) if not copied(word.lower())]
            while kept and kept[-1].lower() in LABEL_STOPWORDS:
                kept.pop()
            event["event_label"] = " ".join(kept) or (event.get("description") or label)


def remove_copied_example(found, example_where):
    """Removes the example place of the prompt, e.g. "kitchen of his house", which the LLM sometimes copies."""
    try:
        example = [place.lower() for place in json.loads(example_where)[:3]]
    except ValueError:
        return
    for event in found_events(found):
        if [place.lower() for place in (event.get("where") or [])][:3] == example:
            event["where"] = []
