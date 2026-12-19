# GROUP 1: NEW FILE
"""An agent that asks a user about their day and only asks about what is still missing.

It has the same methods as the DayInterviewer of the course, so the notebooks, the simulated user and the evaluation
of the course run it as they are. Every answer of the user goes through the same 5 steps:

    1. read: one LLM call labels the roles of all the events in the answer
    2. check: rules fix what a small LLM gets wrong, such as times, durations and people (checks.py)
    3. update: the answer fills the current event, and the other activities in it are queued
    4. score: if the current event is saturated (saturation.py), the next question is chosen (policy.py)
    5. ask: the LLM words the question, with a fixed sentence if that fails

The LLM does the language and the code makes the decisions. The event types, the example places, make_event (the
JSON of an event, with "when" in the format of the course), save and the coreference chains come from the
DayInterviewer of the course.
"""
import json
import os
import re
import time
from datetime import datetime

from group1.checks import (check_answer, to_clock, find_minutes, split_people, is_person, not_others,
                           get_example_words)
from group1.doubles import is_same_label, is_same_event, is_same_picture
from group1.policy import choose_next, to_minutes, get_end
from group1.saturation import get_score
from group1.time_words import say_clock
from src.cltl.demo_chatbot.day_interviewer import (DayInterviewer, EXAMPLE_DAYS, OUTPUT_FOLDER, STOP_WORDS,
                                                   NAME_PATTERN, parse_json, slug)

LIST_SLOTS = ["what", "with_what", "with_whom", "where"]

# what the user can say besides an answer
STOP_PHRASES = ["that's everything", "thats everything", "that's all", "thats all", "nothing else", "that's it",
                "no thanks", "no thank you"]
# spoken ways to stop, e.g. "Oh stop" or "Okay, bye", only in a short answer, so "that's it for the morning, then I
# cycled to work" does not end the interview
STOP_IN_SHORT_ANSWER = {"stop", "bye", "goodbye", "quit"}
NO_MORE = ["no", "nope", "nothing", "no nothing", "not really"]
# the user is annoyed by the questions of the agent
COMPLAINT = re.compile(r"same question|already (said|told|answered|asked)|^(no,? )?i (just )?said(\W*$|,| that| it| so)|as i said|i told you|"
                       r"told you (that|already)|stupid|not listening|you asked (that|this|me that)|asked (that|this) before")
# words that are not a name, also ones heard in spoken chats, e.g. "Thank you." gave "Nice to meet you, Thank!"
NOT_A_NAME = {"he", "she", "they", "him", "her", "them", "hi", "hello", "hey", "i", "my", "me", "yes", "pronouns",
              "thank", "thanks", "you", "okay", "ok", "oh", "so", "um", "uh", "well", "sure", "no", "and", "was",
              "is", "am", "the", "a", "it", "name", "stop", "bye", "good", "morning", "please", "sorry", "what"}

# step 1: a short meaning per event type for the prompt. With example labels the LLM copied "coffee with the
# neighbour" from the example days, so the types are explained instead
TYPE_MEANINGS = {
    "personal_care": "waking up, washing, getting dressed, going to sleep",
    "meal": "eating or drinking: breakfast, lunch, dinner, a coffee",
    "travel": "going somewhere: cycling, driving, walking or taking the bus to a place",
    "study": "lectures, studying, group work for school or university",
    "work": "paid work and meetings for work",
    "household": "chores at home: cooking, cleaning, laundry, dishes",
    "shopping": "buying things: groceries, a present",
    "social": "meeting or talking with friends, neighbours or colleagues for fun",
    "communication": "calls, video calls, messages",
    "leisure": "relaxing: series, TV, reading, gaming",
    "sport": "exercise: gym, running, a sports class",
    "family": "taking care of or doing things with children or family",
    "health": "doctor, medicine, therapy",
    "hobby": "hobbies such as gardening, music, painting",
    "pet_care": "walking or feeding a pet",
    "special": "something unusual or important that happened today",
}

# step 5: the parts of a follow-up question, and short acknowledgements instead of reading the event back, since
# "Got it: breakfast at 08:00 for 25 minutes." is an explicit confirmation and sounds unnatural
QUESTION_PARTS = {"start_time": "what time did it start",
                  "how_long": "how long did it take",
                  "where": "where were you",
                  "with_whom": "who were you with",
                  "what": "what was it about (food, things, topics)",
                  "with_what": "what did you use (tools, devices, transport)"}
ACKNOWLEDGEMENTS = ["Okay!", "Nice.", "Ah, alright.", "Sounds good.", "Oh nice.", "Alright, thanks!", "Cool."]
# the time a question about a part of the day is about, to choose am or pm
PART_TIMES = {"morning": "09:00", "afternoon": "14:00", "evening": "19:00"}


class Group1DayInterviewer(DayInterviewer):
    def __init__(self, client, model, examples_folder=EXAMPLE_DAYS, output_folder=OUTPUT_FOLDER, threshold=0.7,
                 max_follow_ups=2, max_events=20, llm_questions=True, log_file=None):
        """Creates the agent.
        params
        client: OpenAI client for the llama.cpp server
        model: the model served by llama.cpp
        examples_folder: folder with the example days, used for the event types and the example places
        output_folder: folder in which the day is saved
        threshold: the saturation score at which an event is done
        max_follow_ups: the number of follow-up questions after which an event is done
        max_events: the number of events after which the interview ends
        llm_questions: let the LLM word the follow-up questions, instead of fixed sentences
        log_file: file in which every turn is logged, or None
        """
        super().__init__(client, model, examples_folder, output_folder)
        self.threshold = threshold
        self.max_follow_ups = max_follow_ups
        self.max_events = max_events
        self.llm_questions = llm_questions
        self.log_file = log_file
        self.state = "name"
        self.current = None      # the event the conversation is about now
        self.queue = []          # activities the user mentioned, asked about later
        self.events = []         # finished events
        self.photos = []         # photos not asked about yet
        self.photo_now = None    # the photo asked about last
        self.seen_photos = []    # (scene, description) of the photos the agent already has
        self.last_photo_time = 0
        self.asked_gaps = set()
        self.asked_after = set()
        self.closing_asked = False
        self.asked_parts = set()
        self.reason = "opening"  # why the last question was asked, for the log
        self.asked_slots = []
        self.nr_of_acks = 0
        self.question_time = None  # the time the last question was about, to choose am or pm
        self.last_key = None       # the gap, after or part question asked last, e.g. ("gap", key)
        self.asked_name_again = False
        self.home_later = False    # the interview started with the photos, the home town comes after them
        self.type_meanings = "; ".join(f"{event_type} = {TYPE_MEANINGS[event_type]}"
                                       for event_type in self.event_types if event_type in TYPE_MEANINGS)
        self.example_words = get_example_words(examples_folder)  # to catch copies from the example days
        self.said = ""           # everything the user said, to check a value was really said

    ## The methods of the DayInterviewer of the course: start, respond, finish and done
    def start(self):
        self.turn_id = 1
        self.question_id = 1
        self.question = "Hi! I'd love to hear about your day. What's your name, and should I say he, she or they?"
        self.log_turn("agent", self.question)
        return self.question

    def respond(self, utterance):
        utterance = (utterance or "").strip()
        self.turn_id += 1
        self.log_turn("user", utterance)
        text = utterance.lower().strip(".! ")
        if wants_to_stop(text):
            reply = self.finish()
        else:
            reply = getattr(self, f"_on_{self.state}")(utterance)
        self.turn_id += 1
        self.question_id = self.turn_id
        self.question = reply
        self.log_turn("agent", reply)
        return reply

    @property
    def done(self):
        return self.state == "done"

    ## Getting to know the user: the name and the pronoun in one question, then the home town
    def _on_name(self, utterance):
        self.name = find_name(utterance)
        if self.name is None:
            # no name heard, e.g. "Thank you.": ask once more, then go on with "friend"
            if not self.asked_name_again:
                self.asked_name_again = True
                return "Sorry, I didn't catch your name. What's your name?"
            self.name = "friend"
        words = set(re.findall(r"[a-z]+", utterance.lower()))
        if words & {"she", "her"}:
            self.pronoun = "her"
        elif words & {"he", "him", "his"}:
            self.pronoun = "his"
        else:
            self.pronoun = "their"
        if self.photos:
            # the live test starts with photos of the highlights of the day, so the interview starts with them too
            self.state = "talk"
            self.home = "unknown"
            self.home_later = True
            return f"Nice to meet you, {self.name}! Let's start with your photos. " + self.ask_about_photo()
        self.state = "home"
        return f"Nice to meet you, {self.name}! And which town and country do you live in?"

    def _on_home(self, utterance):
        # e.g. "Amsterdam in the Netherlands" for "I live in Amsterdam in the Netherlands", since it ends up in "where"
        home = re.sub(r"^(yes,?\s+)?(i live in|i'm from|i am from|i live|in)\s+", "", utterance.strip(" ."), flags=re.I)
        self.home = home or "unknown"
        self.state = "talk"
        if self.photos:
            return self.ask_about_photo()
        self.reason = "opening"
        return "What time did your day start, and what was the first thing you did?"

    ## One turn about the day, in 5 steps
    def _on_talk(self, utterance):
        turns = [("Agent", self.question_id, self.question), ("User", self.turn_id, utterance)]
        if self.current is not None:
            self.current["turns"] += turns

        # 1. read: the LLM labels the roles
        found = self.read_answer(utterance)
        # 2. check: rules fix times, durations, people and copies
        self.said += " " + utterance.lower()
        check_answer(found, utterance, self.time_reference(), self.said, self.example_words,
                     self.get_example_where())
        complaint = is_complaint(utterance)
        if complaint:
            found["new_events"] = []  # "you're asking the same questions" is not an activity
        # 3. update: fill the current event, queue the rest
        asked_how_long = self.reason == "follow_up" and "how_long" in self.asked_slots
        nr_of_new = self.add_to_events(found, turns)
        if asked_how_long and self.current is not None and self.current.get("how_long") is None:
            self.current["how_long"] = find_minutes(utterance)  # the agent asked how long and the LLM missed it
        if complaint:
            self.close_event()
            return "Sorry about that, let's move on. " + self.next_question()

        if self.reason == "closing":
            if nr_of_new > 0:
                self.closing_asked = False  # the user added something, so "anything else?" is asked again later
            if nr_of_new == 0 and self.current is None:
                return self.finish()
            if utterance.lower().strip(".! ") in NO_MORE:
                return self.finish()
        # 4. score and 5. ask
        return self.next_question()

    ## Step 1: reading the answer, with one LLM call that is forced into a JSON schema
    def event_schema(self):
        text_list = {"type": "array", "items": {"type": "string"}}
        slots = ["event_type", "event_label", "description", *LIST_SLOTS, "start_words", "start_time", "how_long"]
        return {"type": "object", "required": slots,
                "properties": {"event_type": {"type": "string", "enum": list(self.event_types)},
                               "event_label": {"type": "string"},
                               "description": {"type": "string"},
                               "what": text_list, "with_what": text_list, "with_whom": text_list, "where": text_list,
                               "start_words": {"type": "string"},  # the time words, read by checks.py
                               "start_time": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                               "how_long": {"anyOf": [{"type": "integer"}, {"type": "null"}]}}}

    def read_answer(self, utterance):
        """What is in the answer: new information for the current event, other activities, and the slots for which
        the user said nobody or nothing."""
        current = None
        if self.current:
            current = {slot: self.current.get(slot) for slot in ["event_label", "start_time", "how_long", *LIST_SLOTS]}
        known = [event["event_label"] for event in self.events + self.queue if event.get("event_label")]
        instruction = f"""
            You read {self.name}'s answer in an interview about {self.pronoun} day.
            {self.name} lives in {self.home}. Write in the third person, e.g. "kitchen of {self.pronoun} house".
            The question was: "{self.question}"
            The activity we are talking about (can be null): {json.dumps(current, ensure_ascii=False)}
            Activities we already know (do NOT repeat them): {json.dumps(known, ensure_ascii=False)}

            Return JSON with:
            - current_update: the slots of the activity we are talking about that the answer gives (or the first
              activity in the answer if we are not talking about one yet), null if there is nothing new
            - new_events: the OTHER activities in the answer, in the order they happened
            - said_none: slots of the current activity for which the user said nobody or nothing,
              from: with_whom, with_what, what, where
            The slots of an activity: event_type (one of {", ".join(self.event_types)}), event_label (short, e.g.
            "breakfast"), description (short, without the subject), what, with_what, with_whom (with the relation,
            e.g. "{self.pronoun} roommate Lisa"), where (from specific to general, ending with town, country and
            continent, e.g. {self.get_example_where()}), start_words, start_time ("HH:MM", 24 hours), how_long
            (minutes).
            start_words: copy the exact words the user used for the START time, e.g. "ten to four", "at 5",
            "half past seven", "7:30"; "" if the user did not say a time for this activity.
            with_whom is only people. with_what is only things the user used (tools, devices, food, a vehicle),
            never people. Put each person separately: ["Jonas", "Mila"], not ["Jonas and Mila"].
            What the event types mean: {self.type_meanings}
            One activity can have small steps: do not split them, e.g. the alarm, snoozing and getting up are one
            activity "waking up".
            The examples above are only examples: never copy them. If the user did not say a place, where is [].
            If the user did not say a clock time, start_time is null (not "00:00").
            Only use what the user said. Use [] for unknown lists and null for an unknown start_time or how_long.
            """
        schema = {"type": "object", "required": ["current_update", "new_events", "said_none"],
                  "properties": {"current_update": {"anyOf": [self.event_schema(), {"type": "null"}]},
                                 "new_events": {"type": "array", "items": self.event_schema()},
                                 "said_none": {"type": "array", "items": {"type": "string", "enum": LIST_SLOTS}}}}
        messages = [{"role": "system", "content": instruction},
                    {"role": "user", "content": f"User: {utterance}\n\nJSON:"}]
        try:
            response = self.client.chat.completions.create(
                model=self.model, temperature=0, messages=messages,
                response_format={"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}})
            return parse_json(response.choices[0].message.content) or {}
        except Exception as e:
            # a server without json_schema, so the prompt only asks for JSON
            try:
                response = self.client.chat.completions.create(model=self.model, temperature=0, messages=messages)
                return parse_json(response.choices[0].message.content) or {}
            except Exception as e2:
                print("Could not read the answer:", e, e2)
                return {}

    def time_reference(self):
        """The time the conversation is about, to choose am or pm, e.g. "at 8" after dinner is 20:00. This is the time
        of the current event, or the time the last question was about. Not the event that was finished last, since
        photos of the evening then made all the morning pm."""
        if self.current is not None and self.current.get("start_time"):
            return self.current["start_time"]
        return self.question_time

    ## Step 3: updating the events
    def add_to_events(self, found, turns):
        """Empty slots are filled, new values are added to the lists, other activities are queued.
        Returns the number of new events."""
        update = found.get("current_update")
        new_events = [slots for slots in found.get("new_events") or [] if isinstance(slots, dict)]
        # the conversation was not about an event (an answer to a photo, gap or after question), so the
        # first activity in the answer becomes the current one
        answer_starts_new = self.current is None
        if answer_starts_new and not (update and (update.get("event_label") or update.get("description"))):
            update = new_events.pop(0) if new_events else None
        # more about the event that was just closed, e.g. "...and I was alone", updates it instead of making
        # a copy, and the last question comes back
        added_to_last = False
        if (answer_starts_new and update and self.events
                and is_same_label((update.get("event_label") or "").lower(), self.events[-1].get("event_label"))):
            self.update_event(self.events[-1], update)
            added_to_last = True
            update = new_events.pop(0) if new_events else None
        nr_of_new = 0
        if self.current is None and update and (update.get("event_label") or update.get("description")):
            self.current = self.new_event(update, turns)
            nr_of_new += 1
        elif self.current is not None and update:
            self.update_event(self.current, update)

        if self.current is not None:
            for slot in found.get("said_none") or []:
                if slot in LIST_SLOTS and slot not in self.current["answered_empty"]:
                    self.current["answered_empty"].append(slot)

        known = [(event.get("event_label") or "").lower() for event in self.events + self.queue]
        if self.current is not None:
            known.append((self.current.get("event_label") or "").lower())
        added = []
        for slots in new_events:
            label = (slots.get("event_label") or "").lower()
            earlier = [event for event in self.events if is_same_label(label, event.get("event_label"))]
            if self.current is not None and label and is_same_label(label, self.current.get("event_label")):
                self.update_event(self.current, slots)  # the LLM gave the current event as a "new" one
            elif earlier:
                self.update_event(earlier[-1], slots)   # a correction: "the lecture was at 10:26 actually"
            elif label and label not in known:
                known.append(label)
                added.append(self.new_event(slots, turns))
                nr_of_new += 1
        if answer_starts_new:
            self.queue = added + self.queue  # the rest of this answer comes before older queued activities
        else:
            self.queue = self.queue + added
        if added_to_last and nr_of_new == 0:
            self.forget_last_question()
        return nr_of_new

    def new_event(self, slots, turns):
        event = {"turns": list(turns), "answered_empty": [], "follow_ups": 0}
        for slot in ["event_type", "event_label", "description", "start_time", "how_long"]:
            event[slot] = slots.get(slot)
        for slot in LIST_SLOTS:
            event[slot] = list(slots.get(slot) or [])
        if self.photo_now is not None:
            event["photo_from_vlm"] = self.photo_now  # this event is the answer to the photo question
            self.photo_now = None
        self.clean_event(event)
        return event

    def update_event(self, event, slots):
        for slot in ["event_type", "event_label", "description", "start_time", "how_long"]:
            if not event.get(slot) and slots.get(slot):
                event[slot] = slots[slot]
        for slot in LIST_SLOTS:
            for value in slots.get(slot) or []:
                if value and value not in event[slot]:
                    event[slot].append(value)
        self.clean_event(event)

    def clean_event(self, event):
        event["start_time"] = to_clock(event.get("start_time"))
        for slot in LIST_SLOTS:
            event[slot] = list(dict.fromkeys(event[slot]))  # no doubles in a list
        if not isinstance(event.get("how_long"), int) or event["how_long"] <= 0:
            event["how_long"] = None
        # one value per person, and the user is not someone they were with
        nobody = not_others(self.name)
        event["with_whom"] = [person for person in split_people(event["with_whom"])
                              if str(person).lower() not in nobody]
        # people in with_what belong in with_whom, e.g. "with_what": ["Jonas", "Mila"]. A person can also be
        # known from another event of the day, e.g. "Ahmed" from the dinner
        people = {str(person).lower() for person in event["with_whom"]}
        known = {str(person).lower() for other in self.events + self.queue + [self.current]
                 if isinstance(other, dict) and isinstance(other.get("with_whom"), list) for person in other["with_whom"]}
        for value in list(event["with_what"]):
            if is_person(value, people | known):
                event["with_what"].remove(value)
                for person in split_people([value]):
                    if person.lower() not in people and person.lower() not in nobody:
                        event["with_whom"].append(person)
                        people.add(person.lower())

    def close_event(self):
        if self.current is not None:
            if self.current.get("event_label") or self.current.get("description"):
                self.events.append(self.current)
            self.current = None

    ## Step 4: scoring the current event and choosing the next question (saturation.py, policy.py)
    def next_question(self):
        acknowledgement = ""
        while True:
            reason, info = choose_next(self.current, self.queue, self.events, self.threshold, self.max_follow_ups,
                                       self.max_events, self.asked_gaps, self.asked_after, self.closing_asked,
                                       self.asked_parts)
            self.reason = reason
            self.question_time = None
            self.last_key = None
            self.asked_slots = info.get("slots", [])

            if reason == "follow_up":
                self.current["follow_ups"] += 1
                return acknowledgement + self.follow_up_question(self.current, info["slots"])

            # the current event is saturated: close it, with one short acknowledgement per turn
            if self.current is not None:
                if not acknowledgement:
                    acknowledgement = self.acknowledge() + " "
                self.close_event()
                continue

            # a photo that came in during the conversation about another event
            if self.photos and reason != "finish":
                return acknowledgement + self.ask_about_photo()
            # all photos done: now the home town, then "What time did your day start?" (_on_home)
            if self.home_later and reason != "finish":
                self.home_later = False
                self.state = "home"
                self.reason = "opening"
                return acknowledgement + "And which town and country do you live in?"

            if reason == "queued":
                self.current = self.queue.pop(0)
            elif reason == "gap":
                self.asked_gaps.add(info["key"])
                self.last_key = ("gap", info["key"])
                self.question_time = info["start"]
                # times as words, since the robot says them out loud, e.g. "between eight and five past one"
                return acknowledgement + f"What did you do between {say_clock(info['start'])} and {say_clock(info['end'])}?"
            elif reason == "after":
                self.asked_after.add(info["key"])
                self.last_key = ("after", info["key"])
                self.question_time = minutes_to_clock(get_end(info["event"]))
                label = info["event"].get("event_label") or "that"
                return acknowledgement + f"What did you do after {label}?"
            elif reason == "part":
                self.asked_parts.add(info["part"])
                self.last_key = ("part", info["part"])
                self.question_time = minutes_to_clock(get_end(info["event"])) if info["rest"] \
                    else PART_TIMES[info["part"]]
                if info["rest"]:
                    label = info["event"].get("event_label") or "that"
                    return acknowledgement + f"And the rest of the {info['part']}, after {label}?"
                return acknowledgement + f"What did you do in the {info['part']}?"
            elif reason == "closing":
                self.closing_asked = True
                return acknowledgement + "Is there anything else from today you'd like to add?"
            else:
                return acknowledgement + self.finish()

    def forget_last_question(self):
        """The last question was not answered because a photo came in, so it may be asked again."""
        if self.last_key is None:
            return
        kind, key = self.last_key
        {"gap": self.asked_gaps, "after": self.asked_after, "part": self.asked_parts}[kind].discard(key)
        self.last_key = None

    ## Step 5: asking
    
    def follow_up_question(self, event, slots):
        """The question about the empty slots of an event, worded by the LLM or as a fixed sentence."""
        label = event.get("event_label") or "that"
        simple = f"About {label}: {' and '.join(QUESTION_PARTS[slot] for slot in slots)}?"
        simple = simple[0].upper() + simple[1:]
        if not self.llm_questions:
            return simple
        said = " / ".join(text for speaker, _, text in event["turns"] if speaker == "User")[-400:]
        prompt = (f"Write ONE short, warm, natural question (max 25 words) to {self.name} about the activity "
                  f"\"{label}\" (what they said: \"{said}\"). Ask exactly these things and nothing else: "
                  f"{'; '.join(QUESTION_PARTS[slot] for slot in slots)}. No lists, no greeting. Only the question.")
        try:
            response = self.client.chat.completions.create(
                model=self.model, temperature=0.3, max_tokens=60, messages=[{"role": "user", "content": prompt}])
            question = response.choices[0].message.content.strip().strip('"')
            if 5 < len(question) < 220 and question.endswith("?"):
                return question
        except Exception as e:
            print("Could not word the question:", e)
        return simple

    def acknowledge(self):
        """A short, varied backchannel. The next question already shows what the agent understood."""
        text = ACKNOWLEDGEMENTS[self.nr_of_acks % len(ACKNOWLEDGEMENTS)]
        self.nr_of_acks += 1
        return text

    ## Photos: the image model describes a photo, and the agent asks about it
    def add_photo(self, scene, description, objects, image_ref=None):
        """Called with the description of a new photo. Returns the photo question if it is asked right away (the
        first photo once the interview runs), or None if it is asked later.

        With the camera on, a new picture comes every 20 seconds, mostly of the same scene. So a picture like one the
        agent already has is skipped, there are 3 minutes between photos after the first 3 (the live test starts with
        a couple), and only the first photo interrupts. Later ones wait until the current event is done."""
        text = description or scene or ""
        scene = (scene or "").strip().lower()
        for seen_scene, seen_text in self.seen_photos:
            if (scene and scene == seen_scene) or is_same_picture(text, seen_text):
                return None
        if len(self.seen_photos) >= 3 and self.last_photo_time and time.time() - self.last_photo_time < 180:
            return None
        self.seen_photos.append((scene, text))
        self.photos.append({"scene": scene, "description": description, "objects": list(objects or []),
                            "image_ref": image_ref})
        first_photo = self.last_photo_time == 0
        if self.state == "talk" and first_photo:
            # the photo replaces the open question, which may come back later, and the current event waits in the
            # queue, otherwise both questions came in a row
            self.forget_last_question()
            if self.current is not None:
                self.queue.insert(0, self.current)
                self.current = None
            reply = "Oh, a photo! Let's talk about that first. " + self.ask_about_photo()
            self.turn_id += 1
            self.question = reply
            self.question_id = self.turn_id
            self.log_turn("agent", reply)
            return reply
        return None

    def ask_about_photo(self):
        self.photo_now = self.photos.pop(0)
        self.last_photo_time = time.time()
        self.reason = "photo"
        self.question_time = None  # a photo can be from any time of the day
        description = (self.photo_now["description"] or self.photo_now["scene"] or "").strip().rstrip(".")
        if not description:
            return "You shared a photo. Could you describe what is on it: who and what can be seen, and where?"
        description = description[0].lower() + description[1:]
        return f"I see {description}. What was happening here, and when was it?"

    def photo_roles(self, event, photo):
        """Which roles the photo shows, for the "photo" field of the course format. The labels of the image model
        are only hints: a role only counts if the user also gave a value for it."""
        labels = [label.lower() for label in photo["objects"]]
        roles = []
        if event.get("with_whom") and any(label in ["person", "people", "man", "woman", "child"] for label in labels):
            roles.append("with_whom")
        if event.get("where") and photo.get("scene"):
            roles.append("where")
        for role in ["what", "with_what"]:
            if any(label in value.lower() for value in event.get(role, []) for label in labels):
                roles.append(role)
        return {"note": photo["description"] or photo["scene"], "fills": roles, "image_ref": photo.get("image_ref")}

    ## The end: merging doubles, sorting and saving in the format of the course
    def finish(self):
        self.close_event()
        all_events = self.events + [event for event in self.queue if event.get("event_label")]
        self.queue = []
        self.state = "done"
        if not all_events:
            return "Thank you! You did not tell me about any events, so there is nothing to save."
        self.day = self.make_day(all_events)
        os.makedirs(self.output_folder, exist_ok=True)
        file_name = f"day_{slug(self.name)[:40]}_group1_t{self.threshold}_{datetime.now():%Y%m%d_%H%M}.json"
        self.path = os.path.join(self.output_folder, file_name)
        self.save(with_chains=True)
        nr = len(self.day)
        return f"Thank you for telling me about your day! I saved {nr} event{'s' if nr > 1 else ''}."

    def make_day(self, events):
        # 1. merge doubles, each event with all the events before it, not only the one right before it, otherwise
        # "driving line 24" stayed 3 times in the live test. An event without a time (often the answer to a photo)
        # gets the time of its double instead of a made-up hour
        merged = []
        for event in events:
            double = next((other for other in merged if is_same_event(other, event)), None)
            if double is None:
                merged.append(event)
                continue
            if not double.get("start_time") and event.get("start_time"):
                # the one told with a time has the better label, e.g. "reuniting child" and not "family reunion"
                double["event_label"], double["event_type"] = event["event_label"], event["event_type"]
            self.update_event(double, event)
            double["turns"] += event["turns"]
            if event.get("photo_from_vlm") and not double.get("photo_from_vlm"):
                double["photo_from_vlm"] = event["photo_from_vlm"]
        events = merged

        # 2. sort on start time, an event without a time stays after the event before it
        order = []
        last = -1
        for event in events:
            start = to_minutes(event.get("start_time"))
            last = start if start is not None else last + 0.5
            order.append((last, event))
        order.sort(key=lambda pair: pair[0])
        merged = [event for _, event in order]

        # 3. the events in the format of the example days, with make_event of the course
        home = [part.strip() for part in self.home.split(",") if part.strip()] + ["Europe"]
        day = {}
        for i, event in enumerate(merged):
            how_long = event.get("how_long")
            next_event = merged[i + 1] if i + 1 < len(merged) else None
            if how_long is None and event.get("start_time") and next_event and next_event.get("start_time"):
                # no duration: take a short gap to the next event
                gap = to_minutes(next_event["start_time"]) - to_minutes(event["start_time"])
                if 0 < gap <= 120:
                    how_long = gap
            if event["where"] and home[0].lower() not in " ".join(event["where"]).lower():
                event["where"] = event["where"] + [place for place in home if place not in event["where"]]
            if not event.get("start_time") and i > 0 and get_end(merged[i - 1]):
                self.hour = get_end(merged[i - 1]) // 60

            self.turns = event["turns"]
            self.photo = self.photo_roles(event, event["photo_from_vlm"]) if event.get("photo_from_vlm") else None
            slots = {slot: event.get(slot) for slot in ["event_type", "event_label", "description", "start_time",
                                                        *LIST_SLOTS]}
            slots["how_long"] = how_long
            day_event = self.make_event(slots)
            if how_long is None:
                day_event["how_long"] = None
            if self.photo is not None and day_event.get("photo"):
                day_event["photo"]["file"] = self.photo.get("image_ref")
            day[f"event{i + 1}"] = day_event
            if get_end(event):
                self.hour = get_end(event) // 60
        self.photo = None
        return day

    ## A log of every turn, for the analysis
    def log_turn(self, speaker, text):
        """Adds the turn to the log file, with the current event, its score and why the question was asked."""
        if not self.log_file:
            return
        os.makedirs(os.path.dirname(self.log_file) or ".", exist_ok=True)
        line = {"turn_id": self.turn_id, "speaker": speaker, "text": text,
                "current_event": self.current.get("event_label") if self.current else None,
                "score": get_score(self.current) if self.current else None,
                "asked_slots": self.asked_slots, "reason": self.reason,
                "nr_of_events": len(self.events), "nr_of_queued": len(self.queue)}
        with open(self.log_file, "a") as log:
            log.write(json.dumps(line, ensure_ascii=False) + "\n")


def wants_to_stop(text):
    words = re.findall(r"[a-z']+", text.lower())
    if text in STOP_WORDS:
        return True
    if len(words) <= 4 and STOP_IN_SHORT_ANSWER & set(words):
        return True
    return len(words) <= 6 and any(phrase in text for phrase in STOP_PHRASES)


def is_complaint(utterance):
    return COMPLAINT.search(utterance.lower()) is not None


def find_name(utterance):
    """The name in an answer such as 'My name is Emma' (NAME_PATTERN of the course) or 'Alex, he pronouns.'. The
    parse_name of the course takes the first 3 words, so this takes the first word with a capital that is not a
    pronoun or a greeting, or None if there is no name."""
    match = NAME_PATTERN.search(utterance)
    if match:
        return match.group(1)
    words = [word for word in re.findall(r"[A-Za-z][\w'-]*", utterance) if word.lower() not in NOT_A_NAME]
    capitals = [word for word in words if word[0].isupper()]
    if capitals:
        return capitals[0]
    # a word without a capital is only a name in a short answer, e.g. "alex", and not in "Yes, I want to talk
    # to you.", which gave "Nice to meet you, Want!"
    all_words = re.findall(r"[A-Za-z][\w'-]*", utterance)
    return words[0].capitalize() if words and len(all_words) <= 2 else None


def minutes_to_clock(minutes):
    """The "HH:MM" time of a number of minutes after midnight, or None."""
    return None if minutes is None else f"{(minutes // 60) % 24:02d}:{minutes % 60:02d}"
