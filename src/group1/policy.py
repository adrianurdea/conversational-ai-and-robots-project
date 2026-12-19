# GROUP 1: NEW FILE
"""Chooses what the agent asks next. This is only code, without the LLM, so it can be tested without a server.

The baselines either ask about every hour and every slot, or ask three broad questions. This agent goes through a
fixed order instead and takes the first that applies:

1. follow_up: the current event is not saturated yet, so ask about its 2 empty slots that are worth the most
2. queued: the user already mentioned another activity, so talk about that one now
3. gap: there are more than 45 minutes between two events, e.g. "What did you do between X and Y?"
4. after: the last event ends before 22:00, e.g. "What did you do after the dinner?"
5. part: a part of the day has no events, or stops 2 hours before its end, e.g. "What did you do in the evening?",
   once per part of the day
6. closing: "Is there anything else from today you'd like to add?"
7. finish: the closing question was asked already, or the day has 20 events

Photos are not in this list. The day interviewer asks about a photo as soon as the current event is done.
"""
from group1.saturation import is_complete, get_slots_to_ask

MIN_GAP = 45          # minutes
LATE = 22 * 60        # 22:00 in minutes
# (part, start, end) in minutes
PARTS = [("morning", 6 * 60, 12 * 60), ("afternoon", 12 * 60, 18 * 60), ("evening", 18 * 60, 23 * 60)]


def to_minutes(time):
    """The time in minutes after midnight, e.g. 510 for '08:30', or None if there is no time."""
    if not time or ":" not in str(time):
        return None
    try:
        hour, minute = str(time).split(":")[:2]
        return int(hour) * 60 + int(minute)
    except ValueError:
        return None


def to_time(minutes):
    """The time of a number of minutes after midnight, e.g. '08:30' for 510."""
    return f"{(minutes // 60) % 24:02d}:{minutes % 60:02d}"


def get_end(event):
    """The end of an event in minutes after midnight, or None if it has no start time."""
    start = to_minutes(event.get("start_time"))
    if start is None:
        return None
    return start + (event.get("how_long") or 0)


def get_gaps(events):
    """All gaps of more than MIN_GAP minutes between the end of an event and the start of the next one, as
    (length, end, start), the biggest gap first."""
    timed = [event for event in events if to_minutes(event.get("start_time")) is not None]
    timed.sort(key=lambda event: to_minutes(event["start_time"]))
    gaps = []
    for event, next_event in zip(timed, timed[1:]):
        end = get_end(event)
        start = to_minutes(next_event["start_time"])
        if start - end > MIN_GAP:
            gaps.append((start - end, end, start))
    gaps.sort(reverse=True)
    return gaps


def choose_next(current, queue, events, threshold=0.7, max_follow_ups=2, max_events=20,
                asked_gaps=(), asked_after=(), closing_asked=False, asked_parts=()):
    """Returns what to do next as (reason, info), see the list at the top of this file."""
    if current is not None and not is_complete(current, threshold, max_follow_ups):
        return "follow_up", {"slots": get_slots_to_ask(current)}

    nr_of_events = len(events) + (1 if current is not None else 0)
    if nr_of_events >= max_events:
        return "finish", {}

    if queue:
        return "queued", {"event": queue[0]}

    all_events = list(events) + ([current] if current is not None else [])
    for _, end, start in get_gaps(all_events):
        if (end, start) not in asked_gaps:
            return "gap", {"start": to_time(end), "end": to_time(start), "key": (end, start)}

    timed = [event for event in all_events if get_end(event) is not None]
    if timed:
        last = max(timed, key=get_end)
        key = (last.get("event_label"), get_end(last))
        if get_end(last) < LATE and key not in asked_after:
            return "after", {"event": last, "key": key}

    # a part of the day with no events, or that stops early. Without this step, the agent closed a conversation at
    # lunch when the user only talked about the morning
    for part, part_start, part_end in PARTS:
        if part in asked_parts:
            continue
        in_part = [event for event in timed if part_start <= to_minutes(event["start_time"]) < part_end]
        if not in_part:
            return "part", {"part": part, "rest": False}
        last_in_part = max(in_part, key=get_end)
        if get_end(last_in_part) < part_end - 120:
            return "part", {"part": part, "rest": True, "event": last_in_part}

    if closing_asked:
        return "finish", {}
    return "closing", {}
