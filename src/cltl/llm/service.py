import logging
import re
import threading
from collections import defaultdict, deque
from typing import Optional

from cltl.combot.event.emissor import TextSignalEvent
from cltl.combot.infra.config import ConfigurationManager
from cltl.combot.infra.event import Event, EventBus
from cltl.combot.infra.event.util import extract_scenario_id
from cltl.combot.infra.resource import ResourceManager
from cltl.combot.infra.time_util import timestamp_now
from cltl.combot.infra.topic_worker import TopicWorker
from emissor.representation.scenario import TextSignal

from cltl.llm.api import LLM
from cltl.llm.describe_objects import describe_objects, extract_objects
# >>> GROUP1 START: our agents (group1 or a course baseline)
from group1.agents import Agents
# <<< GROUP1 END

logger = logging.getLogger(__name__)

NR_OF_HISTORY_TURNS = 12
# Utterances that are answered with the latest object description without
# asking the LLM; compared after lowercasing and removing punctuation. Any
# other phrasing is classified by the LLM, see _is_look_request.
LOOK = {"what do you see", "what did you see", "look", "what is there", "what s there",
        "what can you see", "describe what you see"}
NOTHING_SEEN = "I don't see anything at the moment."
# >>> GROUP1 START: what we say when the interview is already over
CLOSING = "Thanks again for telling me about your day! Your day is saved; you can close the chat now."
# GROUP1: speech recognition cuts a sentence at every pause ("I started showering at" / "7:50"). We collect the
# pieces and answer when the user has been quiet for this many seconds.
SPEECH_PAUSE = 2.0
# <<< GROUP1 END
_PUNCTUATION = re.compile(r"[^\w\s]")

class LLMService:
    """
    Answers user utterances with an LLM. Objects recognised by the object
    recognition service are kept per scenario and given to the LLM as what
    the agent currently sees.
    """
    @classmethod
    def from_config(cls, llm: LLM, event_bus: EventBus, resource_manager: ResourceManager,
                    config_manager: ConfigurationManager):
        config = config_manager.get_config("cltl.llm")
        topic_object = config.get("topic_object") if "topic_object" in config else None

        # >>> GROUP1 START: read the [group1.agent] settings
        agents = Agents.from_config(config_manager)
        return cls(config.get("topic_in"), config.get("topic_out"), topic_object,
                   llm, event_bus, resource_manager, agents)
        # <<< GROUP1 END

    def __init__(self, input_topic: str, output_topic: str, object_topic: Optional[str], llm: LLM,
                 event_bus: EventBus, resource_manager: ResourceManager,
                 # >>> GROUP1 START: without agents the module works like before (free LLM chat)
                 agents: Optional[Agents] = None):
                 # <<< GROUP1 END
        self._llm = llm
        self._event_bus = event_bus
        self._resource_manager = resource_manager
        self._input_topic = input_topic
        self._output_topic = output_topic
        self._object_topic = object_topic
        self._history = defaultdict(lambda: deque(maxlen=NR_OF_HISTORY_TURNS))
        self._observations = {}
        self._last_description = {}
        self._topic_worker = None
        # >>> GROUP1 START: one agent per chat (scenario_id -> agent)
        self._agent_settings = agents
        self._agents = {}
        self._closed = set()                  # chats in which we already said goodbye
        self._early_photos = {}               # photos that came before the agent started (scenario_id -> list)
        self._speech = {}                     # scenario_id -> pieces of speech not answered yet
        self._speech_timers = {}
        self._speech_lock = threading.Lock()
        self._answer_lock = threading.RLock()  # one answer at a time (speech is answered from a timer thread)
        # <<< GROUP1 END

    def start(self, timeout=30):
        topics = [self._input_topic] + ([self._object_topic] if self._object_topic else [])
        self._topic_worker = TopicWorker(topics, self._event_bus, provides=[self._output_topic],
                                         resource_manager=self._resource_manager, processor=self._process,
                                         buffer_size=64, name=self.__class__.__name__)
        self._topic_worker.start().wait()

    def stop(self):
        if not self._topic_worker:
            return

        self._topic_worker.stop()
        self._topic_worker.await_stop()
        self._topic_worker = None

    def _process(self, event: Event):
        if self._object_topic and event.metadata.topic == self._object_topic:
            self._process_object(event)
        elif event.metadata.topic == self._input_topic:
            self._process_text(event)
        else:
            logger.warning("Ignoring event on unexpected topic %s", event.metadata.topic)

    def _process_text(self, event: Event[TextSignalEvent]):
        text = event.payload.signal.text
        if not text or not text.strip():
            return

        scenario_id = extract_scenario_id(event)
        # >>> GROUP1 START: speech is answered after a pause, typed text right away
        if self._agent_settings is not None and is_speech(event):
            self._collect_speech(scenario_id, text.strip(), event)
            return
        self._answer(scenario_id, text, event)

    def _collect_speech(self, scenario_id, text, event):
        logger.info("Speech piece in scenario %s: %r", scenario_id, text)
        with self._speech_lock:
            self._speech.setdefault(scenario_id, []).append(text)
            if scenario_id in self._speech_timers:
                self._speech_timers[scenario_id].cancel()
            timer = threading.Timer(SPEECH_PAUSE, self._answer_speech, args=(scenario_id, event))
            timer.daemon = True
            self._speech_timers[scenario_id] = timer
            timer.start()

    def _answer_speech(self, scenario_id, event):
        # pieces that come in while we are still answering wait for the next answer
        with self._answer_lock:
            with self._speech_lock:
                pieces = self._speech.pop(scenario_id, [])
            if pieces:
                self._answer(scenario_id, " ".join(pieces), event,
                             outdated=lambda: bool(self._speech.get(scenario_id)))

    def _answer(self, scenario_id, text, event, outdated=None):
        """GROUP1: outdated() says whether the user spoke again while we were thinking. Then we do not send this
        reply (it would be a second question in flight); the new speech is read next and answered once."""
        with self._answer_lock:
            history = self._history[scenario_id]
            # <<< GROUP1 END

            # >>> GROUP1 START: our agent answers instead of the free LLM chat
            if self._agent_settings is not None:
                response = self._agent_respond(scenario_id, text)
            elif self._is_look_request(text, scenario_id):
                # the old code, only used without agents
                response = self._last_description.get(scenario_id) or NOTHING_SEEN
            else:
                response = self._llm.respond(text, list(history), self._observations.get(scenario_id, []))
            # <<< GROUP1 END

            if not response:
                return
            # GROUP1: a goodbye is always sent
            if outdated is not None and outdated() and scenario_id not in self._closed:
                logger.info("Not sending %r in scenario %s: the user spoke again", response, scenario_id)
                return

            history.append(("user", text))
            history.append(("assistant", response))

            self._event_bus.publish(self._output_topic,
                                    Event.for_scenario_payload(scenario_id, self._create_payload(response, scenario_id),
                                                               source=event))

    # >>> GROUP1 START: the platform greets first ("Do you want to talk to me?"). The user's first answer
    # ("yes") starts our agent, so "yes" is never taken as the user's name.
    def _agent_respond(self, scenario_id: str, text: str) -> str:
        agent = self._agents.get(scenario_id)
        try:
            if agent is None:
                agent = self._agent_settings.new_agent(scenario_id)
                self._agents[scenario_id] = agent
                logger.info("Started %s agent for scenario %s", self._agent_settings.agent, scenario_id)
                # GROUP1: photos that came before the start
                for scene, scene_description, labels, image_ref in self._early_photos.pop(scenario_id, []):
                    if hasattr(agent, "add_photo"):
                        agent.add_photo(scene, scene_description, labels, image_ref=image_ref)
                return agent.start()
            if agent.done:
                # GROUP1: we said goodbye once; after that we stay quiet (on a robot every noise, other people
                # or its own voice would get the goodbye again)
                if scenario_id in self._closed:
                    return None
                self._closed.add(scenario_id)
                return CLOSING
            response = agent.respond(text)
            if agent.done:
                self._closed.add(scenario_id)
                logger.info("Interview of scenario %s done, saved to %s", scenario_id, getattr(agent, "path", None))
            return response
        except Exception:
            logger.exception("Agent failed on %r in scenario %s", text, scenario_id)
            return "Sorry, something went wrong on my side. Could you say that again?"
    # <<< GROUP1 END

    def _is_look_request(self, text: str, scenario_id: str) -> bool:
        """Whether the user asks what the agent sees.

        An exact match with one of the LOOK phrases is accepted without asking
        the LLM. Otherwise the LLM decides, but only when there is something
        to describe: without a description the normal LLM reply is just as good,
        and it saves a call to the LLM.
        """
        normalized = " ".join(_PUNCTUATION.sub(" ", text.lower()).split())
        if normalized in LOOK:
            return True
        if not self._last_description.get(scenario_id):
            return False

        return self._llm.is_look_request(text)

    def _process_object(self, event: Event):
        scenario_id = extract_scenario_id(event)
        objects = extract_objects(event)
        self._observations[scenario_id] = list(dict.fromkeys(label for _, label in objects))
        description = describe_objects(objects)
        self._last_description[scenario_id] = description
        logger.info("Observations for scenario %s: %s", scenario_id, self._observations[scenario_id])
        # >>> GROUP1 START: give the photo to our agent. Uploading a photo is not a chat message, so if our agent
        # wants to ask about the photo right away, we send the question to the chat ourselves (text_out)
        agent = self._agents.get(scenario_id)
        scene = next((label for kind, label in objects if kind == "scene"), "")
        scene_description = next((label for kind, label in objects if kind == "scene_description"), "")
        labels = [label for kind, label in objects if kind not in ("scene", "scene_description")]
        if agent is None and self._agent_settings is not None:
            # GROUP1: the photos can come before the user's first words: keep them for the agent
            self._early_photos.setdefault(scenario_id, []).append((scene, scene_description, labels, event.id))
            logger.info("Photo kept until the interview starts in scenario %s", scenario_id)
        if agent is not None and hasattr(agent, "add_photo") and not agent.done:
            try:
                with self._answer_lock:  # GROUP1: not at the same time as an answer to speech
                    question = agent.add_photo(scene, scene_description, labels, image_ref=event.id)
            except Exception:
                logger.exception("add_photo failed in scenario %s", scenario_id)
                question = None
            if question:
                self._event_bus.publish(self._output_topic,
                                        Event.for_scenario_payload(scenario_id,
                                                                   self._create_payload(question, scenario_id),
                                                                   source=event))
        # <<< GROUP1 END

    def _create_payload(self, response, scenario_id):
        response = without_dashes(response)  # GROUP1: every reply we send, also the photo questions
        signal = TextSignal.for_scenario(scenario_id, timestamp_now(), timestamp_now(), None, response)
        # for_agent, not for_speaker: annotates the signal as coming from the
        # agent, which is what puts the reply on the agent's side of the chat.
        return TextSignalEvent.for_agent(signal)


# >>> GROUP1 START: speech in pieces
def is_speech(event) -> bool:
    """An AsrTextSignalEvent comes from speech recognition, a TextSignalEvent from the chat window."""
    payload = event.payload
    kind = payload.get("type") if isinstance(payload, dict) else getattr(payload, "type", "")
    return "asr" in str(kind or type(payload).__name__).lower()
# <<< GROUP1 END


# >>> GROUP1 START: no em/en dashes in what the robot says or shows (the LLM likes "—")
def without_dashes(text: str) -> str:
    text = re.sub(r"\s*[\u2014\u2013]\s*(?=\d)", "-", text)   # "9–10" -> "9-10"
    text = re.sub(r"\s*[\u2014\u2013]\s*", ", ", text)         # "a walk — nice" -> "a walk, nice"
    return re.sub(r",\s*([,.?!])", r"\1", text).strip(" ,")
# <<< GROUP1 END
