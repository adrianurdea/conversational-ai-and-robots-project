# GROUP 1: NEW FILE
"""Tests that doubles are merged when the day is saved, e.g. "driving line 24" saved three times in the live
evaluation of 9 December, or the photo answer "family reunion" next to "reuniting child"."""
import os
import sys
import tempfile

R = os.path.join(os.path.dirname(__file__), "..")
sys.path[:0] = [os.path.join(R, "src"), os.path.join(R, "..", "ma-communicative-robots")]
from group1.day_interviewer import Group1DayInterviewer  # noqa: E402
from group1.doubles import is_double_label  # noqa: E402

EXAMPLES = os.path.join(R, "..", "ma-communicative-robots", "data", "example_days")


def make_agent():
    agent = Group1DayInterviewer(None, "fake", EXAMPLES, tempfile.mkdtemp())
    agent.name, agent.home = "Kofi", "The Hague, Netherlands"
    return agent


def event(agent, label, start=None, turn=1, event_type="work"):
    return agent.new_event({"event_type": event_type, "event_label": label, "start_time": start},
                           [("User", turn, f"(answer {turn})")])


def test_double_labels():
    assert is_double_label("family reunion", "reuniting child")
    assert is_double_label("bird watching", "birdwatching")
    assert is_double_label("checking bus", "checking the bus")
    assert is_double_label("drinking coffee", "coffee break")
    # a shared common verb is not enough
    assert not is_double_label("checking the bus", "checking social media")
    assert not is_double_label("walking the dog", "walking to the bus")
    assert not is_double_label("lunch", "drinking coffee")


def test_doubles_with_other_events_in_between():
    agent = make_agent()
    events = [event(agent, "cycling to depot", "05:00", 1), event(agent, "driving line 24", "05:00", 2),
              event(agent, "break", "05:05", 3), event(agent, "cycling to depot", "05:15", 4)]
    day = agent.make_day(events)
    labels = [e["event_label"] for e in day.values()]
    assert labels.count("cycling to depot") == 1
    assert len(day) == 3


def test_photo_event_without_time_gets_the_time_of_its_double():
    agent = make_agent()
    photo = event(agent, "family reunion", None, 4, "social")   # the answer to the photo: no time
    waking = event(agent, "waking up", "05:00", 12, "personal_care")
    told = event(agent, "reuniting child", "10:45", 30, "special")  # told later, with a time
    day = agent.make_day([photo, waking, told])
    assert len(day) == 2
    reunion = [e for e in day.values() if e["event_label"] == "reuniting child"][0]
    assert reunion["when"][0] == "10:45"
    assert reunion["event_type"] == "special"
    assert [t["turn_id"] for t in reunion["human_turn"]] == [4, 30]
    # in time order: waking up first
    assert day["event1"]["event_label"] == "waking up"


def test_same_activity_at_other_times_stays():
    agent = make_agent()
    events = [event(agent, "driving the bus", "06:15"), event(agent, "driving the bus", "09:00"),
              event(agent, "driving the bus", "11:30")]
    assert len(agent.make_day(events)) == 3
