# GROUP 1: NEW FILE
"""Automatic checks on one chat, without the LLM: the problems we found by hand in the chats of 2 December, as
numbers, so that versions of the agent can be compared.

Run it on a saved chat or a turn log:

    .venv/bin/python scripts/check_chat.py conversations/2026-12-02_1357_alex_group1_v0.4
    .venv/bin/python scripts/check_chat.py logs/949ceb9a-38e6-47b0-b069-75e07845364c_turns.jsonl

What it counts:
- odd_values: values that cannot be right, e.g. "I was alone" saved as a person
- made_up_values: times and durations the agent says ("Got it: ... at 10:30 for 60 minutes") or saved in the
  day, that the user never said (correctness)
- got_it: how many "Got it:" lines, and turns with two of them (naturalness)
- same_question_shape: follow-up questions in a row that ask the same slots (interrogation)
- asked_again: the same slot asked twice for the same event (Grice: quantity)
- user_repairs: user turns with a correction or complaint ("wrong", "actually", "I told you") (MIDAS negative acts)
- bad_grammar: "What did you do after leave for work?" (a raw label pasted in a template)
- efficiency: events saved per user turn, words per agent turn
"""
import json
import os
import re
import sys

REPAIR_WORDS = re.compile(r"\b(wrong|actually|told you|already (said|told)|i said|not what|that's not|no,)\b", re.I)
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
                "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
                "forty-five": 45, "fifty": 50, "sixty": 60, "ninety": 90}
BASE_VERBS = r"(leave|arrive|arrived|go|went|get|got|finish|finished|have|had|meet|take|start|wake|left)"


def said_times(user_text):
    """All clock times the user said, as (hour, minute) on a 24 hour clock, also "at 5 pm", "11 am", "8"."""
    times = set()
    text = user_text.lower()
    for hour, minute, half in re.findall(r"\b(\d{1,2})[:.](\d{2})\s*(am|pm|a\.m\.|p\.m\.)?", text):
        hour, minute = int(hour), int(minute)
        times |= {(hour, minute), ((hour + 12) % 24, minute)}
    for hour, _ in re.findall(r"\b(\d{1,2})\s*(am|pm|a\.m\.|p\.m\.|o'clock|o clock)", text):
        hour = int(hour)
        times |= {(hour, 0), ((hour + 12) % 24, 0)}
    for hour in re.findall(r"\b(?:at|from|until|till|to|around|before|after|by)\s+(\d{1,2})\b(?![:.]\d)", text):
        hour = int(hour)
        times |= {(hour, 0), ((hour + 12) % 24, 0)}
    for word, number in NUMBER_WORDS.items():
        if re.search(rf"\b(at|around|from|until|till)\s+{word}\b", text) and number <= 12:
            times |= {(number, 0), (number + 12, 0)}
        if re.search(rf"\bhalf past {word}\b", text):
            times |= {(number, 30), (number + 12, 30)}
    if "noon" in text or "midday" in text:
        times.add((12, 0))
    return times


def said_minutes(user_text):
    """All durations the user said, in minutes."""
    text = user_text.lower()
    minutes = {int(n) for n in re.findall(r"\b(\d+)\s*(?:min|minutes|mins)\b", text)}
    minutes |= {int(n) * 60 for n in re.findall(r"\b(\d+)\s*(?:h|hours?|hrs?)\b", text)}
    for word, number in NUMBER_WORDS.items():
        if re.search(rf"\b{word}\s+(minutes|mins)\b", text):
            minutes.add(number)
        if re.search(rf"\b{word}\s+hours?\b", text):
            minutes.add(number * 60)
        if re.search(rf"\b{word} and a half hours?\b", text):
            minutes.add(number * 60 + 30)
    if re.search(r"\b(an|one|1) hour\b", text):
        minutes.add(60)
    if "half an hour" in text or "half hour" in text:
        minutes.add(30)
    if re.search(r"\b(an|one) hour and a half\b|\bone and a half hours?\b", text):
        minutes.add(90)
    if "quarter of an hour" in text:
        minutes.add(15)
    # "from 8 to 8:30", "7:30 until 8": a span between two times in the same answer counts
    for answer in text.split("\n"):
        times = sorted({h * 60 + m for h, m in said_times(answer)})
        minutes |= {b - a for a in times for b in times if 0 < b - a <= 12 * 60}
    return minutes


def made_up_in_agent_turn(agent_text, user_text):
    """Times and durations in an agent turn that the user did not say before."""
    times, minutes = said_times(user_text), said_minutes(user_text)
    wrong = []
    for hour, minute in re.findall(r"\b(\d{2}):(\d{2})\b", agent_text):
        if (int(hour), int(minute)) not in times:
            wrong.append(f"{hour}:{minute}")
    for number in re.findall(r"\bfor (\d+) minutes\b", agent_text):
        if int(number) not in minutes:
            wrong.append(f"{number} min")
    return wrong


def made_up_in_day(day, user_text):
    times, minutes = said_times(user_text), said_minutes(user_text)
    wrong = []
    for key, event in (day or {}).items():
        if not key.startswith("event"):
            continue
        when = event.get("when") or []
        if when and re.match(r"^\d{2}:\d{2}$", str(when[0])):
            hour, minute = map(int, when[0].split(":"))
            if (hour, minute) not in times:
                wrong.append(f"{event.get('event_label')}: start {when[0]}")
        if event.get("how_long") and event["how_long"] not in minutes:
            wrong.append(f"{event.get('event_label')}: {event['how_long']} min")
    return wrong


def odd_values(day):
    """Values that cannot be right: "I was alone" as a person, the event itself as a person."""
    odd = []
    for key, event in day.items():
        if not key.startswith("event"):
            continue
        for person in event.get("with_whom") or []:
            if isinstance(person, str) and (re.search(r"\b(alone|nobody|no one|myself|by myself)\b", person, re.I)
                                            or person.lower() == str(event.get("event_label", "")).lower()):
                odd.append(f"{event.get('event_label')}: with_whom '{person}'")
    return odd


def check_chat(turns, day_path=None):
    day = json.load(open(day_path)) if day_path and os.path.exists(day_path) else None
    result = {"agent_turns": 0, "user_turns": 0, "got_it": 0, "double_got_it": 0, "made_up_said": [],
              "same_question_shape": 0, "asked_again": [], "user_repairs": [], "bad_grammar": [],
              "agent_words": 0}
    user_so_far = ""
    previous_slots = None
    asked = set()
    for turn in turns:
        text = turn["text"]
        if turn["speaker"] == "user":
            result["user_turns"] += 1
            user_so_far += "\n" + text
            if REPAIR_WORDS.search(text):
                result["user_repairs"].append(f"turn {turn['turn_id']}: {text}")
            continue
        result["agent_turns"] += 1
        result["agent_words"] += len(text.split())
        count = text.count("Got it:")
        result["got_it"] += count
        result["double_got_it"] += count > 1
        for value in made_up_in_agent_turn(text, user_so_far):
            result["made_up_said"].append(f"turn {turn['turn_id']}: {value}")
        if re.search(rf"\bafter {BASE_VERBS}\b", text, re.I):
            result["bad_grammar"].append(f"turn {turn['turn_id']}: {text}")
        slots = tuple(sorted(turn.get("asked_slots") or []))
        result["follow_ups"] = result.get("follow_ups", 0) + (turn.get("reason") == "follow_up")
        if turn.get("reason") == "follow_up" and slots:
            if slots == previous_slots:
                result["same_question_shape"] += 1
            for slot in slots:
                key = (turn.get("current_event"), slot)
                if key in asked:
                    result["asked_again"].append(f"turn {turn['turn_id']}: {slot} of {turn.get('current_event')}")
                asked.add(key)
            previous_slots = slots
        else:
            previous_slots = None
    result["made_up_saved"] = made_up_in_day(day, user_so_far) if day else []
    result["odd_values"] = odd_values(day) if day else []
    result["events_saved"] = len([key for key in (day or {}) if key.startswith("event")])
    result["events_per_user_turn"] = round(result["events_saved"] / max(result["user_turns"], 1), 2)
    result["words_per_agent_turn"] = round(result["agent_words"] / max(result["agent_turns"], 1), 1)
    # the two metrics we planned: question efficiency and weighted completeness
    result["follow_ups_per_event"] = round(result.get("follow_ups", 0) / max(result["events_saved"], 1), 2)
    result["average_completeness"] = average_completeness(day) if day else None
    last_user = [turn["text"] for turn in turns if turn["speaker"] == "user"][-1:] or [""]
    result["user_quit"] = last_user[0].lower().strip(".! ") in ["bye", "stop", "quit", "exit"]
    return result


def average_completeness(day):
    """The average completeness score (saturation.py, SLOT_POINTS) of the saved events.
    In the saved day "when" holds the start time and "<PHOTO>" means the photo fills the role."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
    from group1.saturation import SLOT_POINTS
    scores = []
    for key, event in day.items():
        if not key.startswith("event"):
            continue
        filled = {"start_time": bool(event.get("when")) and ":" in str(event["when"][0]),
                  "how_long": event.get("how_long") is not None}
        for slot in ["where", "with_whom", "what", "with_what"]:
            filled[slot] = bool(event.get(slot))
        scores.append(sum(points for slot, points in SLOT_POINTS.items() if filled[slot]))
    return round(sum(scores) / len(scores), 2) if scores else None


def summary_row(result):
    return {"turns (agent/user)": f"{result['agent_turns']}/{result['user_turns']}",
            "events saved": result["events_saved"],
            "follow-up questions per event": result.get("follow_ups_per_event"),
            "average weighted completeness": result.get("average_completeness"),
            "events per user turn": result["events_per_user_turn"],
            "words per agent turn": result["words_per_agent_turn"],
            "made-up values said": len(result["made_up_said"]),
            "made-up values saved": len(result["made_up_saved"]),
            "odd values saved": len(result["odd_values"]),
            "'Got it' (double)": f"{result['got_it']} ({result['double_got_it']})",
            "same question shape in a row": result["same_question_shape"],
            "slot asked again": len(result["asked_again"]),
            "user repairs/complaints": len(result["user_repairs"]),
            "bad grammar": len(result["bad_grammar"]),
            "user quit with 'bye'": result["user_quit"]}


def write_check(result, path, meta=None):
    lines = ["# Automatic checks", ""]
    if meta:
        lines += [f"Chat with {meta['name']}, {meta['date']}, version `{meta['version']}`.", ""]
    lines += ["| check | value |", "|---|---|"]
    lines += [f"| {key} | {value} |" for key, value in summary_row(result).items()]
    for key in ["made_up_said", "made_up_saved", "odd_values", "asked_again", "user_repairs", "bad_grammar"]:
        if result[key]:
            lines += ["", f"**{key}**", ""] + [f"- {item}" for item in result[key]]
    with open(path, "w") as file:
        file.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    target = sys.argv[1]
    if os.path.isdir(target):
        log, day = os.path.join(target, "turns.jsonl"), os.path.join(target, "day.json")
    else:
        log, day = target, (sys.argv[2] if len(sys.argv) > 2 else None)
    chat = [json.loads(line) for line in open(log) if line.strip()]
    for key, value in check_chat(chat, day).items():
        print(f"{key}: {value}")
