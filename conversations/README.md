# Our conversations

Every real chat with our agent, with the version of the code that was running. The test chats use made-up names.
Folder name:

    <date>_<time>_<name>_<agent>_<version>      e.g. 2026-12-02_1406_sara_group1_v0.4

| file | what |
|---|---|
| `transcript.md` | the chat to read; for every agent turn: why it asked (`reason`), the event and its score |
| `check.md` | the automatic checks (`scripts/check_chat.py`) |
| `turns.jsonl` | our turn log (copy of `logs/<scenario>_turns.jsonl`) |
| `day.json` | the day the agent saved (copy of `output/day_...json`) |
| `meta.json` | scenario id, date, version, note |

`scripts/replay.py` plays these chats and the test chats in `tests/chats/` again with the current code.

## All chats

| folder | version | who | notes | issues |
|---|---|---|---|---|
| 2026-11-27_1004_emma_group1_v0.2 | v0.2 | Alex as persona Emma | first chat in the chat UI, alarm and snooze split, photo answer lost | fixed in v0.3 |
| 2026-11-27_1022_alex_group1_v0.3 | v0.3 | Alex | camera took the iPhone: dark picture | fixed with `--cam_index 0` |
| 2026-11-27_1023_alex_group1_v0.3 | v0.3 | Alex | "Nice to meet you, Alex he pronouns!" | fixed in v0.4 |
| 2026-11-27_1027_alex_group1_v0.3 | v0.3 | Alex | camera chat in the lecture: "at 00:00", "10:26 AM" lost | fixed in v0.4 |
| 2026-12-02_1357_alex_group1_v0.4 | v0.4 | Alex | camera on | made-up times, "Got it", one activity per answer |
| 2026-12-02_1406_sara_group1_v0.4 | v0.4 | Sara | text only | corrections, "Got it", the same question again |
| 2026-12-09_1505_yan_group1_v0.5.5 | v0.5.5 | professor, persona Jan (as Yan) | **live evaluation**, robot, voice | event F1 0.30 |
| 2026-12-09_1516_marike_group1_v0.5.5 | v0.5.5 | professor, persona Marike | **live evaluation**, robot, voice | event F1 0.31 |
| 2026-12-09_1529_kofi_group1_v0.5.5 | v0.5.5 | professor, persona Kofi | **live evaluation**, robot, voice | event F1 0.12 |
| 2026-12-09_1539_jan_group1_v0.5.5 | v0.5.5 | course simulated user, Jan | **live evaluation**, text | event F1 0.54 |
| 2026-12-09_1550_marike_group1_v0.5.5 | v0.5.5 | course simulated user, Marike | **live evaluation**, text | event F1 0.47 |
| 2026-12-09_1600_kofi_group1_v0.5.5 | v0.5.5 | course simulated user, Kofi | **live evaluation**, text | event F1 0.35 |
