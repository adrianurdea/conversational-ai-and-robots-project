# GROUP 1: NEW FILE
"""Tests for saturation.py and policy.py, without the LLM. Run them with python -m pytest tests/"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from group1.saturation import get_score, get_empty_slots, is_complete, get_slots_to_ask
from group1.policy import choose_next


def make_event(**slots):
    event = {"event_label": "x", "start_time": None, "how_long": None, "where": [], "with_whom": [], "what": [],
             "with_what": [], "answered_empty": [], "follow_ups": 0}
    event.update(slots)
    return event


def test_score():
    assert get_score(make_event()) == 0
    assert get_score(make_event(start_time="08:00", where=["kitchen"])) == 0.5
    full = make_event(start_time="08:00", where=["kitchen"], how_long=30, with_whom=["Lisa"], what=["toast"],
                      with_what=["pan"])
    assert get_score(full) == 1.0


def test_nobody_counts_as_filled():
    event = make_event(start_time="08:00", where=["kitchen"], answered_empty=["with_whom"])
    assert get_score(event) == 0.65
    assert "with_whom" not in get_empty_slots(event)


def test_threshold_and_max_follow_ups():
    event = make_event(start_time="08:00", where=["kitchen"], how_long=30)     # 0.65
    assert not is_complete(event, threshold=0.7)
    assert is_complete(event, threshold=0.6)
    event["follow_ups"] = 2
    assert is_complete(event, threshold=0.7, max_follow_ups=2)


def test_ask_two_most_important_slots():
    assert get_slots_to_ask(make_event()) == ["start_time", "where"]
    assert get_slots_to_ask(make_event(start_time="08:00")) == ["where", "how_long"]


def test_follow_up_then_queued():
    assert choose_next(make_event(start_time="08:00"), [], [])[0] == "follow_up"
    complete = make_event(start_time="08:00", where=["kitchen"], how_long=30, with_whom=["Lisa"])
    assert choose_next(None, [complete], [])[0] == "queued"


def test_biggest_gap_first_and_only_once():
    events = [make_event(start_time="08:00", how_long=30), make_event(start_time="10:00", how_long=60),
              make_event(start_time="16:00", how_long=60)]
    reason, info = choose_next(None, [], events)
    assert reason == "gap" and (info["start"], info["end"]) == ("11:00", "16:00")
    reason, info = choose_next(None, [], events, asked_gaps={info["key"]})
    assert reason == "gap" and (info["start"], info["end"]) == ("08:30", "10:00")


def test_after_then_closing_then_finish():
    events = [make_event(event_label="lunch", start_time="12:00", how_long=60)]
    reason, info = choose_next(None, [], events)
    assert reason == "after"
    all_parts = {"morning", "afternoon", "evening"}  # the parts of the day come before the closing
    assert choose_next(None, [], events, asked_after={info["key"]}, asked_parts=all_parts)[0] == "closing"
    assert choose_next(None, [], events, asked_after={info["key"]}, closing_asked=True,
                       asked_parts=all_parts)[0] == "finish"


def test_no_after_question_late_in_the_day():
    events = [make_event(event_label="tv", start_time="22:30", how_long=60)]
    assert choose_next(None, [], events, asked_parts={"morning", "afternoon", "evening"})[0] == "closing"


def test_stop_at_max_events():
    events = [make_event(start_time=f"{hour:02d}:00", how_long=60) for hour in range(3, 23)]
    assert choose_next(None, [], events, max_events=20)[0] == "finish"


# the helpers of the day interviewer (they import the course code, so its folder has to be on sys.path)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "ma-communicative-robots"))
from group1.checks import find_minutes  # noqa: E402
from group1.doubles import is_same_picture, is_same_label  # noqa: E402


def test_find_minutes():
    assert find_minutes("it took about an hour") == 60
    assert find_minutes("half an hour") == 30
    assert find_minutes("20 minutes or so") == 20
    assert find_minutes("two hours") == 120
    assert find_minutes("one and a half hours") == 90
    assert find_minutes("no idea") is None


def test_same_camera_picture_is_ignored():
    a = "A young man sitting at a desk in front of a laptop in a room"
    b = "A young man is sitting at a desk with a laptop in a room"
    c = "Three people toasting with champagne glasses at a dinner table"
    assert is_same_picture(a, b)
    assert not is_same_picture(a, c)


def test_same_label():
    assert is_same_label("interview", "job interview")
    assert not is_same_label("breakfast", "lunch")


def test_find_name():
    from group1.day_interviewer import find_name
    assert find_name("Alex, he pronouns.") == "Alex"
    assert find_name("My name is Emma. I identify as she/her.") == "Emma"
    assert find_name("I'm Alex, he please") == "Alex"
    assert find_name("alex") == "Alex"


def test_camera_pictures_of_the_same_scene_are_skipped():
    from group1.day_interviewer import Group1DayInterviewer
    examples = os.path.join(os.path.dirname(__file__), "..", "..", "ma-communicative-robots", "data", "example_days")
    agent = Group1DayInterviewer(None, "test", examples, "/tmp/unused")
    agent.add_photo("office", "a person wearing glasses and a dark jacket taking a selfie", ["person"])
    agent.add_photo("office", "a person with glasses holding their hands near their mouth", ["person"])
    assert len(agent.photos) == 1


def test_fix_times():
    from group1.checks import fix_times
    found = {"current_update": None, "new_events": [{"event_label": "lecture", "start_time": "00:00"}]}
    fix_times(found, "I am in my lecture")
    assert found["new_events"][0]["start_time"] is None
    found = {"current_update": {"event_label": "lecture", "start_time": "00:00"}, "new_events": []}
    fix_times(found, "This is happening right now")
    assert found["current_update"]["start_time"] not in (None, "00:00")


def test_remove_copied_example():
    from group1.checks import remove_copied_example
    example = '["kitchen of his house", "kitchen", "his house", "Amsterdam", "Netherlands", "Europe"]'
    found = {"current_update": None, "new_events": [{"where": json.loads(example)}]}
    remove_copied_example(found, example)
    assert found["new_events"][0]["where"] == []


def test_to_clock():
    from group1.checks import to_clock
    assert to_clock("08:30") == "08:30"
    assert to_clock("10:26 AM") == "10:26"
    assert to_clock("2 pm") == "14:00"
    assert to_clock("14.30") == "14:30"
    assert to_clock("9") == "09:00"
    assert to_clock("now") is None
    assert to_clock("25:00") is None


# A part of the day without events is asked before the closing question
def test_asks_missing_part_of_day():
    events = [{"event_label": "breakfast", "start_time": "08:00", "how_long": 30},
              {"event_label": "lecture", "start_time": "08:40", "how_long": 220},
              {"event_label": "lunch", "start_time": "12:30", "how_long": 30},
              {"event_label": "study", "start_time": "13:00", "how_long": 270}]
    after = {("study", 13 * 60 + 270)}
    reason, info = choose_next(None, [], events, asked_after=after)
    assert reason == "part" and info["part"] == "evening"
    assert choose_next(None, [], events, asked_after=after, asked_parts={"evening"})[0] == "closing"
