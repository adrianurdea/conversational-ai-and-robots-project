# GROUP 1: NEW FILE
"""Tests for the problems of our first spoken chat: speech in pieces, stopping and names."""
import os
import sys
import time
from types import SimpleNamespace

R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(R, "src"), os.path.join(R, "..", "ma-communicative-robots"), os.path.join(R, "tests")]

from group1.day_interviewer import wants_to_stop, find_name


def test_spoken_stop():
    for text in ["oh stop", "okay, bye", "bye", "stop please", "no, that's it, thanks", "that's everything"]:
        assert wants_to_stop(text), text
    for text in ["that's it for the morning, then i cycled to work and had a coffee",
                 "i had to stop at the bakery on the way to work",
                 "my name is alex"]:
        assert not wants_to_stop(text), text


def test_no_name_heard():
    assert find_name("Thank you.") is None
    assert find_name("Okay.") is None
    assert find_name("My name is Alex and I") == "Alex"
    assert find_name("alex") == "Alex"


class FakeAgent:
    def __init__(self):
        self.heard = []
        self.done = False

    def start(self):
        return "Hi! What's your name?"

    def respond(self, text):
        self.heard.append(text)
        if wants_to_stop(text.lower().strip(".! ")):
            self.done = True
            return "Thank you, bye!"
        return f"You said: {text}"


def make_service(monkeypatch):
    import cltl.llm.service as service
    sent = []
    agent = FakeAgent()
    monkeypatch.setattr(service, "SPEECH_PAUSE", 0.2)
    monkeypatch.setattr(service, "extract_scenario_id", lambda event: "s1")
    monkeypatch.setattr(service.Event, "for_scenario_payload", lambda scenario_id, payload, source=None: payload)
    bus = SimpleNamespace(publish=lambda topic, payload: sent.append(payload))
    settings = SimpleNamespace(agent="fake", new_agent=lambda scenario_id: agent)
    s = service.LLMService("in", "out", None, None, bus, None, settings)
    monkeypatch.setattr(s, "_create_payload", lambda response, scenario_id: response)
    return s, agent, sent


def speech(text):
    return SimpleNamespace(payload=SimpleNamespace(type="AsrTextSignalEvent", signal=SimpleNamespace(text=text)))


def typed(text):
    return SimpleNamespace(payload=SimpleNamespace(type="TextSignalEvent", signal=SimpleNamespace(text=text)))


def test_speech_pieces_are_joined(monkeypatch):
    s, agent, sent = make_service(monkeypatch)
    s._process_text(typed("yes"))                     # starts the agent
    s._process_text(speech("I started showering at"))
    s._process_text(speech("7:50"))
    time.sleep(0.5)
    assert agent.heard == ["I started showering at 7:50"]
    assert sent == ["Hi! What's your name?", "You said: I started showering at 7:50"]


def test_quiet_after_goodbye(monkeypatch):
    s, agent, sent = make_service(monkeypatch)
    s._process_text(typed("yes"))
    s._process_text(typed("Oh stop"))
    s._process_text(typed("Thank you."))
    s._process_text(speech("hello?"))
    time.sleep(0.5)
    assert sent == ["Hi! What's your name?", "Thank you, bye!"]


def test_outdated_reply_is_not_sent(monkeypatch):
    """The user speaks again while we are thinking: one answer, not two."""
    s, agent, sent = make_service(monkeypatch)
    slow = agent.respond

    def slow_respond(text):
        time.sleep(0.4)
        return slow(text)
    agent.respond = slow_respond
    s._process_text(typed("yes"))
    s._process_text(speech("It took me 30 minutes to wake up"))
    time.sleep(0.3)                                    # pause > SPEECH_PAUSE: we start thinking
    s._process_text(speech("and I was alone in my apartment."))
    time.sleep(1.5)
    assert agent.heard == ["It took me 30 minutes to wake up", "and I was alone in my apartment."]
    assert sent == ["Hi! What's your name?", "You said: and I was alone in my apartment."]


def test_complaints():
    from group1.day_interviewer import is_complaint
    assert is_complaint("You're asking the same questions. Are you stupid?")
    assert is_complaint("As I said, it started at 13:00.")
    assert is_complaint("I already told you that")
    assert not is_complaint("I said goodbye to my mother and cycled to work")


def test_name_in_a_long_answer():
    assert find_name("Yes, I want to talk to you.") is None


def test_no_dashes_in_replies():
    from cltl.llm.service import without_dashes
    assert without_dashes("Nice — how long did it take?") == "Nice, how long did it take?"
    assert without_dashes("Between 9–10, where were you?") == "Between 9-10, where were you?"
    assert without_dashes("Lovely—and who was there?") == "Lovely, and who was there?"
    assert without_dashes("It was great —.") == "It was great."
    for c in "—–":
        assert c not in without_dashes(f"a {c} b {c}")


def test_interview_starts_with_the_photos():
    """The photos come right after "hey": name, then the photos, then the home town."""
    import tempfile
    from test_fake_llm_chat import Fake
    from group1.day_interviewer import Group1DayInterviewer
    a = Group1DayInterviewer(Fake(), "fake", os.path.join(R, "..", "ma-communicative-robots", "data", "example_days"),
                       tempfile.mkdtemp())
    a.start()
    assert a.add_photo("office", "A woman signs a document.", ["person"]) is None
    assert a.add_photo("dining room", "Three people toast with glasses.", ["person"]) is None
    reply = a.respond("I'm Emma, she/her")
    assert reply.startswith("Nice to meet you, Emma! Let's start with your photos. I see a woman signs a document")
    second = a.respond("at five past one I signed the contract with Dr. Bakker in the hospital lab, about 40 minutes")
    assert "toast" in second
    assert "which town" in a.respond("dinner with Lotte and Ahmed at 7 in the living room, an hour")
    assert a.respond("I live in Amsterdam in the Netherlands").startswith("What time did your day start")
    assert a.home == "Amsterdam in the Netherlands"


def test_photos_before_the_start_are_kept(monkeypatch):
    import cltl.llm.service as service
    s, agent, sent = make_service(monkeypatch)
    photos = []
    agent.add_photo = lambda scene, description, labels, image_ref=None: photos.append(description)
    monkeypatch.setattr(service, "extract_objects", lambda event: [("scene", "office"),
                                                                  ("scene_description", "A woman signs.")])
    monkeypatch.setattr(service, "describe_objects", lambda objects: "")
    s._process_object(SimpleNamespace(id="img1", payload=None))
    s._process_text(typed("hey"))
    assert photos == ["A woman signs."]
