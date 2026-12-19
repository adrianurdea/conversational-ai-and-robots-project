# GROUP 1: NEW FILE
"""Reads clock times from the words of the user with rules instead of the LLM.

The small LLM is bad at spoken times, e.g. "ten to two" became 19:55. The time decides half of the event alignment in
the evaluation, so a wrong time can cost a whole event. The LLM therefore only copies the words the user used for the
time (start_words), and these functions turn them into HH:MM, e.g.:

    read_time("ten to four") gives (3, 50), with the hour as said and am or pm still unknown
    to_24h(3, 50) gives "15:50", since 1 to 5 o'clock is in the afternoon
    to_24h(8, 0, reference="19:00") gives "20:00", since the conversation is about the evening

People rarely talk about 1 to 5 at night, and 7 to 11 is in the morning, unless the words say otherwise ("in the
evening", "pm", "dinner") or the conversation is already about the evening (a reference at or after 17:00).
"""
import re

NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
                "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
                "twenty-five": 25, "twenty five": 25, "thirty": 30, "forty": 40, "forty-five": 45,
                "forty five": 45, "fifty": 50, "fifty-five": 55, "fifty five": 55}
MINUTES_BEFORE_HOUR = {"quarter": 15, "a quarter": 15, "half": 30}

PM_WORDS = ["pm", "p.m", "afternoon", "evening", "tonight", "night", "dinner", "supper"]
AM_WORDS = ["am", "a.m", "morning", "breakfast", "woke", "wake", "waking", "alarm", "got up", "get up"]

NUMBER = r"(\d{1,2}|" + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True)) + ")"


def to_number(word):
    """The number of a word or digits, e.g. 7 for 'seven' or '7', or None."""
    word = word.strip().lower()
    if word.isdigit():
        return int(word)
    return NUMBER_WORDS.get(word)


def read_time(words):
    """The time in the words as (hour, minute), the hour as said (1-12, or 0-23 for "19:30"). None if there is
    no clock time in the words."""
    if not words:
        return None
    text = str(words).lower().replace("o'clock", "").replace("-", " ")
    text = re.sub(r"\s+", " ", text)
    if "midnight" in text:
        return (0, 0)
    if "noon" in text or "midday" in text:
        return (12, 0)
    # 19:30, 7.30
    match = re.search(r"\b(\d{1,2})[:.](\d{2})\b", text)
    if match and int(match.group(1)) < 24 and int(match.group(2)) < 60:
        return (int(match.group(1)), int(match.group(2)))
    # half past seven, quarter to nine, ten to four, twenty five past one
    match = re.search(r"\b(a quarter|quarter|half|" + NUMBER[1:-1] + r")(?: minutes)? (past|after|to|before) "
                      + NUMBER + r"\b", text.replace("twenty five", "twenty-five").replace("forty five", "forty-five")
                      .replace("fifty five", "fifty-five"))
    if match:
        before = match.group(1)
        minutes = MINUTES_BEFORE_HOUR.get(before) or to_number(before)
        hour = to_number(match.group(3))
        if minutes is not None and hour is not None and 0 < hour <= 12 and minutes < 60:
            if match.group(2) in ("past", "after"):
                return (hour, minutes)
            return (hour - 1 if hour > 1 else 12, 60 - minutes)
    # half seven, which means 7:30 in the Netherlands and the UK
    match = re.search(r"\bhalf " + NUMBER + r"\b", text)
    if match and to_number(match.group(1)) and to_number(match.group(1)) <= 12:
        return (to_number(match.group(1)), 30)
    # seven thirty, eight fifteen, 7 45
    match = re.search(r"\b" + NUMBER + r" (fifteen|thirty|forty five|forty-five|fifty|twenty|ten|0?5|\d{2})\b", text)
    if match:
        hour = to_number(match.group(1))
        minutes = to_number(match.group(2).replace(" ", "-"))
        if hour is not None and minutes is not None and hour <= 12 and minutes < 60:
            return (hour, minutes)
    # 5 pm, 7am
    match = re.search(r"\b" + NUMBER + r" ?(am|pm|a\.m|p\.m)\b", text)
    if match and to_number(match.group(1)) is not None and to_number(match.group(1)) <= 12:
        return (to_number(match.group(1)), 0)
    # at 5, around eight, from 9, by ten, until 6 (not "5 minutes", "2 hours", "150 students")
    match = re.search(r"\b(?:at|around|about|from|by|since|until|till|before|after)\s+(?:around |about )?"
                      + NUMBER + r"\b(?!\s*(?:minutes?|mins?|hours?|hrs?|people|students|km|euros?))", text)
    if match and to_number(match.group(1)) is not None and 0 < to_number(match.group(1)) <= 12:
        return (to_number(match.group(1)), 0)
    # just a number with o'clock removed above, e.g. "seven" as the whole answer
    match = re.fullmatch(r"\s*" + NUMBER + r"\s*", text)
    if match and to_number(match.group(1)) is not None and 0 < to_number(match.group(1)) <= 12:
        return (to_number(match.group(1)), 0)
    return None


def to_minutes(clock):
    """The minutes after midnight of an "HH:MM" time."""
    hour, minute = clock.split(":")
    return int(hour) * 60 + int(minute)


def to_24h(hour, minute, cues="", reference=None):
    """The "HH:MM" time of an hour as it was said and a minute.
    params
    cues: the time words, the label and the description of the activity
    reference: the "HH:MM" time the conversation is about, e.g. the time of the activity before it
    """
    if hour >= 13 or hour == 0:
        return f"{hour % 24:02d}:{minute:02d}"
    cues = (cues or "").lower()
    said_pm = any(re.search(r"\b" + re.escape(word), cues) for word in PM_WORDS)
    said_am = any(re.search(r"\b" + re.escape(word), cues) for word in AM_WORDS)
    later = reference is not None and to_minutes(reference) >= 17 * 60
    if hour == 12:
        pm = True                       # 12:xx is noon, midnight is said as "midnight"
    elif said_pm and not said_am:
        pm = True
    elif said_am and not said_pm:
        pm = False
    elif hour <= 5:
        # 1-5 o'clock: in the afternoon, unless we are talking about the night (a baker who starts at 03:30)
        pm = not (reference is not None and to_minutes(reference) < 6 * 60)
    elif hour == 6:
        pm = reference is not None and to_minutes(reference) >= 12 * 60
    else:
        # 7-11 o'clock: morning, unless we are already in the evening, or we talk about the afternoon and the
        # morning time would be hours before it while the evening time is soon after, e.g. "at 8" after 16:35 is 20:00
        pm = later
        if not pm and reference is not None and to_minutes(reference) >= 12 * 60:
            morning, evening, now = hour * 60 + minute, (hour + 12) * 60 + minute, to_minutes(reference)
            pm = morning < now - 180 and evening - now <= 4 * 60
    if pm and hour < 12:
        hour += 12
    return f"{hour:02d}:{minute:02d}"


def spoken_to_clock(words, cues="", reference=None):
    """The "HH:MM" time in the words, e.g. "15:50" for "ten to four", or None if they have no clock time."""
    found = read_time(words)
    if found is None:
        return None
    return to_24h(found[0], found[1], f"{words} {cues}", reference)


def has_clock_time(text):
    """True if the text says a clock time at all. Used to drop a time that the LLM made up."""
    if not text:
        return False
    lowered = text.lower()
    if re.search(r"\b(right now|now|at the moment|currently)\b", lowered):
        return True
    parts = re.split(r"[.,;!?]| and | then ", lowered)
    return any(read_time(part) is not None for part in parts)


HOUR_WORDS = ["twelve", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven"]
MINUTE_SAY = {5: "five", 10: "ten", 15: "quarter", 20: "twenty", 25: "twenty-five", 30: "half"}


def say_clock(clock):
    """The time as people say it, e.g. "five past one" for "13:05" and "eight" for "08:00". Times without such a
    phrase, e.g. "10:47", stay as they are. The robot also reads words better than digits."""
    hour, minute = (int(part) for part in clock.split(":"))
    if minute == 0:
        return HOUR_WORDS[hour % 12]
    if minute <= 30 and minute in MINUTE_SAY:
        return f"{MINUTE_SAY[minute]} past {HOUR_WORDS[hour % 12]}"
    if minute > 30 and 60 - minute in MINUTE_SAY:
        return f"{MINUTE_SAY[60 - minute]} to {HOUR_WORDS[(hour + 1) % 12]}"
    return clock
