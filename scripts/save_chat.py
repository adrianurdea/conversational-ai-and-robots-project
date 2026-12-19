# GROUP 1: NEW FILE
"""Saves a chat in conversations/ together with the version of the code that was running, so that every
conversation can be traced back to the version that made it.

After a chat, run from the root of the repository:

    .venv/bin/python scripts/save_chat.py latest            # the newest chat in logs/
    .venv/bin/python scripts/save_chat.py 949ceb9a           # a chat by (the start of) its scenario id
    .venv/bin/python scripts/save_chat.py latest --note "first test with persona Emma"

It makes the folder conversations/<date>_<time>_<name>_<agent>_<version>/ with:
    transcript.md   the chat to read, with per agent turn why it asked (reason) and the score
    turns.jsonl     our turn log (logs/<scenario>_turns.jsonl)
    day.json        the day the agent saved (output/day_...json)
    check.md        the automatic checks (scripts/check_chat.py)
    meta.json       scenario id, time, commit, version tag, settings

The version is the git commit that was running at the time of the chat (the last commit before the chat; with
"(+changes)" if there were changes that were not committed yet). The EMISSOR copy on the course server has the
same scenario id (see conversations/README.md to download it with the images).
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
from check_chat import check_chat, write_check  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def version_at(when):
    """The commit (and tag) that was the newest at time `when`."""
    commit = git("rev-list", "-1", f"--before={when:%Y-%m-%d %H:%M:%S}", "HEAD")
    tag = git("describe", "--tags", "--abbrev=0", commit) if commit else ""
    return commit[:7], tag


def name_from_answer(answer):
    """The name from the first answer, e.g. "My name is Alex and ..." -> Alex (only for the folder name)."""
    match = re.search(r"(?:name is|i am|i'm|call me)\s+([A-Za-z]+)", answer, re.IGNORECASE)
    words = re.findall(r"[A-Za-z]+", answer)
    return (match.group(1) if match else (words[0] if words else "unknown")).capitalize()


def find_log(which):
    logs = [path for path in glob.glob(os.path.join(ROOT, "logs", "*_turns.jsonl"))]
    if which == "latest":
        return max(logs, key=os.path.getmtime)
    matches = [path for path in logs if os.path.basename(path).startswith(which)]
    if len(matches) != 1:
        raise SystemExit(f"{len(matches)} logs start with {which}")
    return matches[0]


def find_day(log_path, name):
    """The day file that was saved at the end of this chat: same name, saved within 2 minutes of the last turn."""
    end = os.path.getmtime(log_path)
    days = [path for path in glob.glob(os.path.join(ROOT, "output", f"day_{name.lower()}*.json"))
            if abs(os.path.getmtime(path) - end) < 120]
    return min(days, key=lambda path: abs(os.path.getmtime(path) - end)) if days else None


def write_transcript(turns, path, meta):
    lines = [f"# Chat with {meta['name']} ({meta['date']})", "",
             f"- agent: `{meta['agent']}`, version `{meta['version']}` (commit `{meta['commit']}`)",
             f"- scenario id (EMISSOR): `{meta['scenario_id']}`", ""]
    if meta.get("note"):
        lines += [f"Note: {meta['note']}", ""]
    lines += ["| turn | who | text | reason | event / score |", "|---|---|---|---|---|"]
    for turn in turns:
        text = turn["text"].replace("|", "/").replace("\n", " ")
        if turn["speaker"] == "agent":
            event = f"{turn.get('current_event') or ''} {turn.get('score') if turn.get('score') is not None else ''}"
            lines.append(f"| {turn['turn_id']} | **agent** | {text} | {turn.get('reason', '')} | {event.strip()} |")
        else:
            lines.append(f"| {turn['turn_id']} | user | {text} | | |")
    with open(path, "w") as file:
        file.write("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("which", help="'latest' or (the start of) a scenario id")
    parser.add_argument("--note", default="")
    parser.add_argument("--agent", default=os.environ.get("GROUP1_AGENT", "group1"))
    args = parser.parse_args()

    log_path = find_log(args.which)
    scenario_id = os.path.basename(log_path).replace("_turns.jsonl", "")
    turns = [json.loads(line) for line in open(log_path) if line.strip()]
    user_turns = [turn["text"] for turn in turns if turn["speaker"] == "user"]
    name = name_from_answer(user_turns[0] if user_turns else "")
    when = datetime.fromtimestamp(os.path.getmtime(log_path))
    commit, tag = version_at(when)
    # code that was changed but not committed yet (we can only know this for a chat that just ended)
    just_ended = (datetime.now() - when).total_seconds() < 3600
    changed = just_ended and bool(git("status", "--porcelain", "src", "config"))

    meta = {"scenario_id": scenario_id, "name": name, "agent": args.agent, "date": f"{when:%Y-%m-%d %H:%M}",
            "commit": commit, "version": (tag or commit) + (" (+changes)" if changed else ""), "note": args.note,
            "nr_of_turns": len(turns)}
    folder = os.path.join(ROOT, "conversations",
                          f"{when:%Y-%m-%d_%H%M}_{name.lower()}_{args.agent}_{tag or commit}")
    os.makedirs(folder, exist_ok=True)
    shutil.copy(log_path, os.path.join(folder, "turns.jsonl"))
    day_path = find_day(log_path, name)
    if day_path:
        shutil.copy(day_path, os.path.join(folder, "day.json"))
        meta["day_file"] = os.path.basename(day_path)
    write_transcript(turns, os.path.join(folder, "transcript.md"), meta)
    write_check(check_chat(turns, day_path), os.path.join(folder, "check.md"), meta)
    with open(os.path.join(folder, "meta.json"), "w") as file:
        json.dump(meta, file, indent=2)
    print("Saved in", os.path.relpath(folder, ROOT))


if __name__ == "__main__":
    main()
