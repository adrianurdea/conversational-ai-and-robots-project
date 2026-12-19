# Reconstructing a day through conversation

Conversational AI and Robots 2026 (VU Amsterdam), Group 1:
Adrian, Emmanuella and Ilay.

We built an agent that talks with someone about their day, on the Leolani robot or in the chat page, and saves
the day as up to 20 events in the course's JSON format. The course gave us two baselines: one asks about every
hour, the other asks three broad questions. Ours sits in between. It reads every activity in an answer, keeps the
ones it can't talk about yet in a queue, and only asks about what is still missing.

## What's in here

- `src/group1/`: our agent, one file per step of a turn (read, check, update, score, ask). It is a subclass of
  the course's `DayInterviewer`, so it runs everywhere the baselines run.
- `src/cltl/llm/service.py`, `config/default.config`: the course's Leolani module, with our changes between
  `GROUP1 START` and `GROUP1 END`. `grep -rn GROUP1 src/ config/` shows all of them.
- `notebooks/`: the course's notebooks with our agent, and `report.ipynb`, which makes every table in our report.
- `notebooks/conversation/`: the course's conversation analyses on our six live chats.
- `conversations/`: every real chat we had, saved with the version that ran it.
- `data/`: the gold days of the live test, our held-out runs and the live chats for the conversation analyses.
- `results/`: the scores behind the report.
- `tests/`: tests that run without the language model.

We used Qwen2.5-3B-Instruct with llama.cpp, because the 7B model of the course was too slow on our laptops.

## How it changed

We worked in small versions and tested every one in a real chat. When something went wrong we wrote it down, fixed
it and added a test.

| Version | What we did |
|---|---|
| v0.1 | Started from the course's Leolani module and got the baseline running in the chat page |
| v0.2 | Our own agent: a score per event, code that decides what to ask next, and photos |
| v0.3 | First chat test. Fixed how we read names and durations like "about an hour", added the camera |
| v0.4 | After a chat with the camera on: read times like "10:26 AM" and stop making up times. From here on we saved every chat per version and scored persona chats with the course evaluation |
| v0.5 | Spoken times are read by rules now, because "ten to two" was saved as 19:55. People move out of `with_what` |
| v0.5.1 | No more copied labels and guessed times, and a photo in the middle of a chat waits its turn |
| v0.5.2 | Wait until the user stops talking, since speech arrives in pieces |
| v0.5.3 | Don't send a reply when the user already said something new |
| v0.5.4 | No long dashes in replies, because the robot reads and shows everything we send |
| v0.5.5 | Keep the photos that come before the interview starts, they got lost. Used in the live evaluation |
| v0.6 | After the live test: merge an event with every earlier double, not only the one before. Ran the course baselines on Kofi |

## Results in short

In the live test the agent found 0.45 of the events (F1) when the simulated user typed, and 0.24 when a professor
talked to Leolani. On the two days we kept aside, v0.6 got 0.48 against 0.38 for v0.5.5 and 0.39 for the
course's part-of-day baseline. The report explains why.
