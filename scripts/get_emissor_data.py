# GROUP 1: NEW FILE
"""Copies the text of our 6 live chats from the EMISSOR recordings to data/emissor/, so the course notebooks in
emissor_evaluation can read them (they read <scenario>/<scenario>.json and text.json).

Typed chats: text.json as it was recorded.

Spoken chats: the recording has no text for the user (the speech recognition was not saved, only the voice
activity), so the course notebooks would see a conversation of the robot alone. We keep what the robot said from
the recording, and put the user turns back from our turn log (turns.jsonl: the text our agent got from the speech
recognition, pieces joined). Questions in our log that the robot never said (dropped because the user spoke
again) stay out. Every user turn we add has the annotation source "group1_turn_log".

Audio and photos are not copied (the professors' voices stay out of git).

    .venv/bin/python scripts/get_emissor_data.py
"""
import copy
import json
import os
import re
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RECORDINGS = os.path.join(ROOT, "..", "emissor_data")
EMISSOR = os.path.join(ROOT, "data", "emissor")
CONVERSATIONS = os.path.join(ROOT, "conversations")

# (scenario id, chat folder in conversations/, spoken)
LIVE_SCENARIOS = [
    ("9ef05cde-34f0-4882-8349-94ac42dd00f4", "2026-12-09_1505_yan_group1_v0.5.5", True),
    ("84b5790b-b778-4324-8705-bfd66eb8c8d5", "2026-12-09_1516_marike_group1_v0.5.5", True),
    ("f1ccc431-1deb-487a-b59d-a88a0d2a6df8", "2026-12-09_1529_kofi_group1_v0.5.5", True),
    ("aca23a12-6275-4191-b706-909f960958b7", "2026-12-09_1539_jan_group1_v0.5.5", False),
    ("fc91e763-ff06-466c-be9e-a8bc67940ab5", "2026-12-09_1550_marike_group1_v0.5.5", False),
    ("6cbbc691-f52f-4f15-aff5-63ddd6bc4ed1", "2026-12-09_1600_kofi_group1_v0.5.5", False),
]


def load(path):
    with open(path) as file:
        return json.load(file)


def get_speaker(signal):
    for mention in signal["mentions"]:
        for annotation in mention["annotations"]:
            if annotation["type"] == "ConversationalAgent":
                return annotation["value"]
    return None


def normal(text):
    # service.py takes the dashes out of what the robot says
    return re.sub(r"[\s\u2013\u2014-]+", " ", text).strip().lower()


def user_signal(template, scenario_id, text, start):
    """A text signal of the user, in the same format as the recorded ones."""
    signal = copy.deepcopy(template)
    signal["id"] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{scenario_id}/{start}/{text}"))
    signal["text"] = text
    signal["seq"] = list(text) if isinstance(signal.get("seq"), list) else text
    signal["time"]["start"], signal["time"]["end"] = start, start + 1
    signal["time"]["container_id"] = scenario_id
    if "ruler" in signal and "container_id" in signal["ruler"]:
        signal["ruler"]["container_id"] = signal["id"]
    mention = signal["mentions"][0]
    signal["mentions"] = [mention]
    mention["id"] = str(uuid.uuid5(uuid.NAMESPACE_URL, signal["id"] + "/speaker"))
    mention["segment"][0]["container_id"] = signal["id"]
    mention["segment"][0]["start"], mention["segment"][0]["stop"] = 0, len(text)
    mention["annotations"] = [{**mention["annotations"][0], "value": "SPEAKER", "source": "group1_turn_log",
                               "timestamp": start}]
    return signal


def spoken_with_user_turns(signals, turns, scenario_id):
    """The robot's turns from the recording, with the user's turns from our log in between."""
    signals = sorted(signals, key=lambda signal: signal["time"]["start"])
    template = next(signal for signal in signals if get_speaker(signal) != "LEOLANI")
    robot = [signal for signal in signals if get_speaker(signal) == "LEOLANI"]
    said = {normal(signal["text"]): signal for signal in robot}
    result, used = [], set()
    # the platform's greeting and the "yes" before our agent starts
    for signal in signals:
        if normal(signal["text"]) == normal(turns[0]["text"]):
            break
        result.append(signal)
        used.add(signal["id"])
    for turn in turns:
        if turn["speaker"] == "agent":
            signal = said.get(normal(turn["text"]))
            if signal and signal["id"] not in used:
                result.append(signal)
                used.add(signal["id"])
        else:
            start = result[-1]["time"]["end"] + 1 if result else 0
            result.append(user_signal(template, scenario_id, turn["text"], start))
    # what the robot said after our log ends (the platform's goodbye)
    result += [signal for signal in robot if signal["id"] not in used and signal["time"]["start"] > result[-1]["time"]["start"]]
    return result


def main():
    for scenario_id, folder, spoken in LIVE_SCENARIOS:
        source, target = os.path.join(RECORDINGS, scenario_id), os.path.join(EMISSOR, scenario_id)
        os.makedirs(target, exist_ok=True)
        scenario = load(os.path.join(source, scenario_id + ".json"))
        scenario["signals"] = {"text": "./text.json"}
        with open(os.path.join(target, scenario_id + ".json"), "w") as file:
            json.dump(scenario, file, indent=2)
        signals = load(os.path.join(source, "text.json"))
        if spoken:
            with open(os.path.join(CONVERSATIONS, folder, "turns.jsonl")) as file:
                turns = [json.loads(line) for line in file if line.strip()]
            signals = spoken_with_user_turns(signals, turns, scenario_id)
        with open(os.path.join(target, "text.json"), "w") as file:
            json.dump(signals, file, indent=2)
        speakers = [get_speaker(signal) for signal in signals]
        print(f"{folder}: {speakers.count('LEOLANI')} robot turns, {len(speakers) - speakers.count('LEOLANI')} user "
              f"turns{' (user turns from our log)' if spoken else ''}")


if __name__ == "__main__":
    main()
