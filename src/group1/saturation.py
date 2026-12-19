# GROUP 1: NEW FILE
"""The saturation of an event: a weighted completeness score that tells the agent when to stop asking about it.

Each slot is worth points, together 1.0: start_time 0.30, where 0.20, how_long 0.15, with_whom 0.15, what 0.10 and
with_what 0.10. The start time is worth the most because the evaluation aligns events mostly on their time, so an
event without the right time never matches. What is worth little because the activity itself almost always comes
with the first answer.

A slot also counts as filled when the user said "nobody" or "nothing" (event["answered_empty"]), so it is not asked
again. An event is saturated at a score of 0.7 or after 2 follow-up questions. Until then the agent asks about the 2
empty slots that are worth the most.
"""

SLOT_POINTS = {"start_time": 0.30, "where": 0.20, "how_long": 0.15,
               "with_whom": 0.15, "what": 0.10, "with_what": 0.10}


def is_filled(event, slot):
    """True if the slot has a value, or if the user said there is none."""
    if slot in event.get("answered_empty", []):
        return True
    value = event.get(slot)
    if isinstance(value, (list, set, str)):
        return len(value) > 0
    return value is not None


def get_score(event):
    """The weighted completeness of an event: the points of its filled slots."""
    score = 0
    for slot, points in SLOT_POINTS.items():
        if is_filled(event, slot):
            score += points
    return round(score, 2)


def get_empty_slots(event):
    """The empty slots, the ones worth the most first."""
    empty = [slot for slot in SLOT_POINTS if not is_filled(event, slot)]
    return sorted(empty, key=lambda slot: SLOT_POINTS[slot], reverse=True)


def is_complete(event, threshold=0.7, max_follow_ups=2):
    """True if there is nothing left to ask, the score is high enough, or the agent already asked twice."""
    if not get_empty_slots(event):
        return True
    if event.get("follow_ups", 0) >= max_follow_ups:
        return True
    return get_score(event) >= threshold


def get_slots_to_ask(event, number=2):
    """The empty slots to ask about in the next follow-up question."""
    return get_empty_slots(event)[:number]
