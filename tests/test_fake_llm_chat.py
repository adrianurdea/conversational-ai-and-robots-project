# GROUP 1: NEW FILE
"""Runs a whole chat through Group1DayInterviewer with a fake LLM that gives fixed JSON answers. This tests the
photos, spoken times, cleaning of people, acknowledgements and saving with coreference without a language model."""
import json, os, sys, tempfile, types
R = os.path.join(os.path.dirname(__file__), "..")
sys.path[:0] = [os.path.join(R, "src"), os.path.join(R, "..", "ma-communicative-robots")]
from group1.day_interviewer import Group1DayInterviewer

ANSWERS = {  # what the fake LLM "reads" per user answer
 "five past one": {"current_update": {"event_type": "special", "event_label": "signing contract", "description": "", "what": [], "with_what": ["Dr. Bakker"], "with_whom": [], "where": ["hospital lab"], "start_words": "at five past one", "start_time": "01:05", "how_long": 40}, "new_events": [], "said_none": []},
 "ten to two": {"current_update": None, "new_events": [{"event_type": "communication", "event_label": "calling parents", "description": "", "what": [], "with_what": [], "with_whom": ["her mother and father"], "where": ["outside the hospital"], "start_words": "ten to two", "start_time": "19:55", "how_long": 15}], "said_none": []},
 "dishes at 8": {"current_update": None, "new_events": [{"event_type": "meal", "event_label": "dinner", "description": "", "what": [], "with_what": [], "with_whom": ["Ahmed"], "where": [], "start_words": "at 7 in the evening", "start_time": "19:00", "how_long": 60}, {"event_type": "household", "event_label": "doing the dishes", "description": "", "what": [], "with_what": ["Ahmed"], "with_whom": ["me"], "where": ["kitchen"], "start_words": "at 8", "start_time": "08:00", "how_long": 20}], "said_none": []},
}
class Fake:
    def __init__(self): self.chat = types.SimpleNamespace(completions=self)
    def create(self, model, messages, **kw):
        user = messages[-1]["content"]
        if "Mentions:" in user:
            names = user.split("Mentions:\n")[1].split("\n")
            content = json.dumps({"entities": [{"name": n, "type": "person", "description": "", "mentions": [n]} for n in names]})
        elif "JSON:" in user:
            content = json.dumps(next((v for k, v in ANSWERS.items() if k in user), {"current_update": None, "new_events": [], "said_none": []}))
        else:
            content = "Who were you with?"
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=content))])


def test_whole_chat_with_fake_llm():
    out = tempfile.mkdtemp()
    a = Group1DayInterviewer(Fake(), "fake", os.path.join(R, "..", "ma-communicative-robots", "data", "example_days"), out)
    a.start()
    for u, photo in [("Emma, she/her", None), (None, ("office", "A woman signs a document.")), (None, ("dining room", "Three people toast with glasses.")),
                     ("Amsterdam, Netherlands", None), ("at five past one I signed the contract with Dr. Bakker in the hospital lab, about 40 minutes", None),
                     ("then at ten to two I called my mother and father outside for 15 minutes", None),
                     ("dinner with Ahmed at 7 in the evening, then Ahmed and I did the dishes at 8 in the kitchen for 20 minutes", None), ("that's everything", None)]:
        if photo:
            a.add_photo(photo[0], photo[1], ["person"])
            continue
        a.respond(u)
    day = json.load(open(os.path.join(out, sorted(f for f in os.listdir(out) if f.endswith(".json"))[0])))
    events = {e["event_label"]: e for k, e in day.items() if k.startswith("event")}
    assert events["signing contract"]["when"][0] == "13:05"      # "five past one", not 01:05
    assert events["calling parents"]["when"][0] == "13:50"       # "ten to two", the LLM said 19:55
    assert events["doing the dishes"]["when"][0] == "20:00"      # "at 8" after dinner
    assert events["doing the dishes"]["with_whom"] == ["Ahmed"]  # moved out of with_what, "me" dropped
    assert events["doing the dishes"]["with_what"] == []
    chains = [c["entity_id"] for c in day["coreference_chains"]]
    assert "her_mother" in chains and "her_father" in chains     # "her mother and father" split


def test_time_reference_comes_from_the_question():
    """After a photo of the evening, "at ten past seven" is still the morning."""
    a = Group1DayInterviewer(Fake(), "fake", os.path.join(R, "..", "ma-communicative-robots", "data", "example_days"),
                       tempfile.mkdtemp())
    a.events = [{"event_label": "dinner", "start_time": "18:00", "how_long": 45}]
    a.reason, a.question_time = "photo", None
    assert a.time_reference() is None
    a.question_time = "18:45"   # "What did you do after dinner?"
    assert a.time_reference() == "18:45"


def test_copied_labels_and_people_are_removed():
    """The answer "a coffee with Jonas and Mila" became "coffee with the neighbour"."""
    from group1.checks import remove_copied_values, get_example_words
    words = get_example_words(os.path.join(R, "..", "ma-communicative-robots", "data", "example_days"))
    said = "i cycled to university for my lecture, then i had a coffee with jonas and mila."
    found = {"current_update": None, "new_events": [
        {"event_label": "coffee with the neighbour", "with_whom": ["the neighbour", "Jonas", "Mila"]},
        {"event_label": "cycling to university", "with_whom": []}]}
    remove_copied_values(found, said, words)
    assert found["new_events"][0]["event_label"] == "coffee"
    assert found["new_events"][0]["with_whom"] == ["Jonas", "Mila"]
    assert found["new_events"][1]["event_label"] == "cycling to university"


def test_one_time_is_not_given_to_every_activity():
    """The answer "Lunch started at 12" must not give grocery shopping 12:00 too."""
    from group1.checks import fix_spoken_times
    found = {"current_update": {"event_label": "lunch", "start_words": "", "start_time": "12:00"},
             "new_events": [{"event_label": "grocery shopping", "start_words": "", "start_time": "12:00"}]}
    fix_spoken_times(found, "Lunch started at 12, and it took 30 minutes. Then I did groceries.")
    assert found["new_events"][0]["start_time"] is None     # no time words for it: we ask instead of guessing
    one = {"current_update": {"event_label": "lunch", "start_words": "", "start_time": "00:00"}, "new_events": []}
    fix_spoken_times(one, "Lunch started at 12")
    assert one["current_update"]["start_time"] == "12:00"


def test_photo_replaces_the_open_question():
    """A photo during the chat replaces our open question, which can be asked again."""
    a = Group1DayInterviewer(Fake(), "fake", os.path.join(R, "..", "ma-communicative-robots", "data", "example_days"),
                       tempfile.mkdtemp())
    a.start(); a.respond("Emma, she/her"); a.respond("Amsterdam")
    a.asked_gaps.add((600, 720)); a.last_key = ("gap", (600, 720))
    reply = a.add_photo("office", "A woman signs a document.", ["person"])
    assert reply.startswith("Oh, a photo!")
    assert (600, 720) not in a.asked_gaps
