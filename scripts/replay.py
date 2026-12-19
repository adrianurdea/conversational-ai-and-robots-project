# GROUP 1: NEW FILE
"""Plays the user turns of a saved chat or a test chat again with the current code, to check that a fix works and
that nothing else broke. Needs only the LLM server, not Docker or the chat.

Run from the root of the repository:

    .venv/bin/python scripts/replay.py tests/chats/correction.txt
    .venv/bin/python scripts/replay.py conversations/2026-12-02_1406_sara_group1_v0.4
    .venv/bin/python scripts/replay.py tests/chats/*.txt          # all test chats

A test chat is a text file with one user turn per line:
    # comment
    PHOTO: scene | what the image model says      (a camera picture comes in)
    My name is Sara, she/her.
    EXPECT breakfast start=08:00 how_long=30       (checked at the end, on the saved day)
    EXPECT breakfast with_whom~mom                 (~ means: one of the values contains this)
    EXPECT no_event=finish                          (no saved event label contains this)
    EXPECT lecture start=none how_long=None         (no clock time saved for it, no duration)
    EXPECT not_asked=with_whom@shower               (no follow-up asked with_whom about the shower)
    EXPECT no_text=Got it:                          (no agent turn contains this text)
    GOLD day1_emma_student                          (the user plays this example day: the saved day is evaluated
                                                     against it with the course's day_evaluation.py)

A saved chat in conversations/ is replayed with its user turns in the same order. The agent may now ask other
questions than in the real chat, so the answers do not always fit: use it to compare versions, not as a score.
The result goes to conversations/replays/<name>__<version>/ (transcript.md, check.md, day.json).
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from check_chat import check_chat, write_check  # noqa: E402
from group1.agents import Agents  # noqa: E402


def version():
    """The version of the agent code: the last tag, with "+changes" if src/ or config/ changed since that tag."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    tag = git("describe", "--tags", "--abbrev=0").stdout.strip()
    changed = git("diff", "--quiet", tag, "--", "src", "config").returncode != 0
    return tag + ("+changes" if changed else "")


def read_steps(path):
    """(kind, value) steps: ("user", text), ("photo", (scene, description)), ("expect", text)."""
    if os.path.isdir(path):
        steps = []
        for turn in (json.loads(line) for line in open(os.path.join(path, "turns.jsonl")) if line.strip()):
            if turn["speaker"] == "user":
                steps.append(("user", turn["text"]))
            elif turn.get("reason") == "photo" and turn["text"].startswith("I see "):
                description = turn["text"][6:].split(". What was happening")[0]
                steps.append(("photo", ("", description)))
        return steps
    steps = []
    for line in open(path):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("PHOTO:"):
            scene, _, description = line[6:].partition("|")
            steps.append(("photo", (scene.strip(), description.strip())))
        elif line.startswith("EXPECT "):
            steps.append(("expect", line[7:].strip()))
        elif line.startswith("GOLD "):
            steps.append(("gold", line[5:].strip()))
        else:
            steps.append(("user", line))
    return steps


def check_expect(expect, day, turns):
    """Checks one EXPECT line on the saved day (or on the agent turns). Returns (ok, explanation)."""
    events = [event for key, event in (day or {}).items() if key.startswith("event")]
    words = expect.split()
    if words[0].startswith("no_text="):
        phrase = expect.split("=", 1)[1]
        found = [turn["turn_id"] for turn in turns if turn["speaker"] == "agent" and phrase in turn["text"]]
        return not found, f"agent turns with '{phrase}': {found}"
    if words[0].startswith("not_asked="):
        slot, _, label = words[0].split("=", 1)[1].partition("@")
        found = [turn["turn_id"] for turn in turns if turn["speaker"] == "agent" and slot in (turn.get("asked_slots") or [])
                 and label in str(turn.get("current_event") or "").lower() and turn.get("reason") == "follow_up"]
        return not found, f"turns that asked {slot} about '{label}': {found}"
    if words[0].startswith("no_event="):
        part = words[0].split("=", 1)[1].lower()
        found = [event["event_label"] for event in events if part in str(event.get("event_label", "")).lower()]
        return not found, f"events with '{part}': {found}"
    label, conditions = words[0].lower(), words[1:]
    matches = [event for event in events if label in str(event.get("event_label", "")).lower()]
    if not matches:
        return False, f"no event with '{label}' (events: {[event.get('event_label') for event in events]})"
    event = matches[0]
    for condition in conditions:
        if "~" in condition:
            key, value = condition.split("~", 1)
            values = event.get(key) or []
            values = values if isinstance(values, list) else [values]
            if not any(value.lower() in str(v).lower() for v in values):
                return False, f"{event['event_label']}: {key} = {values}, expected something with '{value}'"
        else:
            key, value = condition.split("=", 1)
            if key == "start" and value == "none":
                clock = [v for v in event.get("when") or [] if re.match(r"^\d{2}:\d{2}$", str(v))]
                if clock:
                    return False, f"{event['event_label']}: start {clock[0]}, but the user gave no time"
                continue
            actual = (event.get("when") or [None])[0] if key == "start" else event.get(key)
            if str(actual) != value:
                return False, f"{event['event_label']}: {key} = {actual}, expected {value}"
    return True, f"{event['event_label']}: ok"


def evaluate_against_gold(gold_name, day_path, agents, check_path):
    """The course's task evaluation (events, roles, role-fillers) of the saved day against a GOLD example day."""
    from src.cltl.task_evaluation.day_evaluation import evaluate_files
    gold_path = os.path.join(agents.examples_folder, gold_name + ".json")
    evaluation = evaluate_files(gold_path, day_path, output_file=day_path.replace(".json", "_evaluation.json"),
                                verbose=False)
    lines = ["", f"## Course evaluation against {gold_name}", "",
             "| mode | level | TP | FP | FN | precision | recall | F1 |", "|---|---|---|---|---|---|---|---|"]
    for mode, results in evaluation["modes"].items():
        for level, table in [("events", results["events"]), ("roles", results["roles"]["total"]),
                             ("role-fillers", results["role_fillers"]["total"])]:
            lines.append(f"| {mode} | {level} | {table['tp']} | {table['fp']} | {table['fn']} | "
                         f"{table['precision']} | {table['recall']} | {table['f1']} |")
    lines += ["", "Aligned events (jaccard): " + ", ".join(
        f"{pair['gold_label']} = {pair['system_label']} ({pair['similarity']})"
        for pair in evaluation["modes"]["jaccard"]["event_alignment"])]
    with open(check_path, "a") as file:
        file.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def replay(path, agents):
    name = os.path.basename(path.rstrip("/"))
    name = name[:-4] if name.endswith(".txt") else name
    out = os.path.join(ROOT, "conversations", "replays", f"{name}__{version()}")
    os.makedirs(out, exist_ok=True)
    log_file = os.path.join(out, "turns.jsonl")
    if os.path.exists(log_file):
        os.remove(log_file)
    agent = agents.new_agent(f"replay_{name}")
    agent.log_file = log_file
    agent.output_folder = out
    agent.start()
    steps = read_steps(path)
    expects = [value for kind, value in steps if kind == "expect"]
    started = time.time()
    for kind, value in steps:
        if agent.done:
            break
        if kind == "photo":
            agent.add_photo(value[0], value[1], ["person"], "replay")
        elif kind == "user":
            agent.respond(value)
    if not agent.done:
        agent.respond("that's everything")
    day_files = sorted(glob.glob(os.path.join(out, "day_*.json")), key=os.path.getmtime)
    day_path = os.path.join(out, "day.json")
    if day_files:
        shutil.move(day_files[-1], day_path)
        for old in day_files[:-1]:
            os.remove(old)
    day = json.load(open(day_path)) if os.path.exists(day_path) else None
    turns = [json.loads(line) for line in open(log_file) if line.strip()]
    meta = {"name": name, "date": time.strftime("%Y-%m-%d %H:%M"), "version": version(), "commit": version(),
            "scenario_id": "replay of " + os.path.relpath(path, ROOT), "agent": agents.agent}
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    from save_chat import write_transcript
    write_transcript(turns, os.path.join(out, "transcript.md"), meta)
    result = check_chat(turns, day_path if day else None)
    write_check(result, os.path.join(out, "check.md"), meta)
    results = [check_expect(expect, day, turns) for expect in expects]
    with open(os.path.join(out, "check.md"), "a") as file:
        if results:
            file.write("\n## Expected\n\n" + "\n".join(f"- {'OK  ' if ok else 'FAIL'} {expect}: {why}"
                                                       for expect, (ok, why) in zip(expects, results)) + "\n")
    golds = [value for kind, value in steps if kind == "gold"]
    if golds and day:
        evaluate_against_gold(golds[0], day_path, agents, os.path.join(out, "check.md"))
    print(f"\n=== {name} ({version()}, {time.time() - started:.0f}s) -> {os.path.relpath(out, ROOT)}")
    for turn in turns:
        print(("A: " if turn["speaker"] == "agent" else "U: ") + turn["text"])
    for expect, (ok, why) in zip(expects, results):
        print(f"{'OK  ' if ok else 'FAIL'} EXPECT {expect}: {why}")
    return all(ok for ok, _ in results)


if __name__ == "__main__":
    agents = Agents(agent=os.environ.get("GROUP1_AGENT", "group1"), output_folder="output")
    paths = [path for arg in sys.argv[1:] for path in glob.glob(arg)]
    passed = [replay(path, agents) for path in paths]
    print(f"\n{sum(passed)}/{len(passed)} chats passed their EXPECT lines")
