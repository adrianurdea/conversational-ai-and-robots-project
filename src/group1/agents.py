# GROUP 1: NEW FILE
"""Makes a new agent for every chat in the Leolani module, with the settings from the config.

The agent is set with agent in the section [group1.agent] of config/default.config, or with the environment variable
GROUP1_AGENT:

    group1: the agent in src/group1/day_interviewer.py
    baseline_hour: the DayInterviewer of the course, hour by hour
    baseline_part: the DayInterviewer of the course, per part of the day

The LLM is set with LLM_BASE_URL, LLM_MODEL and LLM_API_KEY, or with llm_base_url and llm_model in the config. The
course code imports "src.cltl.demo_chatbot", so the folder of ma-communicative-robots is put on sys.path.
"""
import logging
import os
import sys

from openai import OpenAI

logger = logging.getLogger(__name__)

AGENTS = ["group1", "baseline_hour", "baseline_part"]


class Agents:
    def __init__(self, agent="group1", course_folder="../ma-communicative-robots", examples_folder=None,
                 output_folder="output", llm_url="http://localhost:8080/v1", model="", api_key="sk-no-key-required",
                 max_events=20, threshold=0.7, max_follow_ups=2, llm_questions=True, log_folder="logs"):
        """Creates the agent factory.
        params
        agent: group1, baseline_hour or baseline_part
        course_folder: folder of the course repository ma-communicative-robots
        examples_folder: folder with the example days, by default the one in the course repository
        output_folder: folder in which the days are saved
        llm_url, model, api_key: the LLM server, the model is asked from the server if it is not given
        max_events, threshold, max_follow_ups, llm_questions: the settings of the group1 agent
        log_folder: folder for the turn log of every chat
        """
        if agent not in AGENTS:
            raise ValueError(f"Unknown agent {agent}, use one of {AGENTS}")
        self.agent = agent
        self.course_folder = os.path.abspath(course_folder)
        self.examples_folder = os.path.abspath(examples_folder or os.path.join(self.course_folder, "data",
                                                                               "example_days"))
        self.output_folder = os.path.abspath(output_folder)
        self.log_folder = os.path.abspath(log_folder)
        self.max_events = max_events
        self.threshold = threshold
        self.max_follow_ups = max_follow_ups
        self.llm_questions = llm_questions
        self.llm_url = llm_url
        self.client = OpenAI(base_url=llm_url, api_key=api_key or "sk-no-key-required")
        self._model = model
        if self.course_folder not in sys.path:
            sys.path.insert(0, self.course_folder)

    @classmethod
    def from_config(cls, config_manager):
        """Creates the agent factory from the section [group1.agent] of the config."""
        try:
            config = config_manager.get_config("group1.agent")
        except Exception:
            config = None

        def setting(key, default=None):
            return config.get(key) if config is not None and key in config else default

        # environment variables go before the config, so tokens never have to be in a file in git
        return cls(agent=os.environ.get("GROUP1_AGENT", setting("agent", "group1")),
                   course_folder=setting("course_folder", "../ma-communicative-robots"),
                   examples_folder=setting("examples_folder"),
                   output_folder=setting("output_folder", "output"),
                   llm_url=os.environ.get("LLM_BASE_URL", setting("llm_base_url", "http://localhost:8080/v1")),
                   model=os.environ.get("LLM_MODEL", setting("llm_model", "")),
                   api_key=os.environ.get("LLM_API_KEY", setting("llm_api_key", "sk-no-key-required")),
                   max_events=int(setting("max_events", 20)),
                   threshold=float(setting("threshold", 0.7)),
                   max_follow_ups=int(setting("max_follow_ups", 2)),
                   llm_questions=str(setting("llm_questions", "true")).lower() in ["true", "1", "yes"],
                   log_folder=setting("log_folder", "logs"))

    @property
    def model(self):
        """The model name. llama-server ignores it but Ollama needs it, so it is asked from the server if not set."""
        if not self._model:
            self._model = self.client.models.list().data[0].id
            logger.info("Using model %s at %s", self._model, self.llm_url)
        return self._model

    def new_agent(self, chat_id=None):
        """A new agent for a chat."""
        if self.agent == "group1":
            from group1.day_interviewer import Group1DayInterviewer
            log_file = os.path.join(self.log_folder, f"{chat_id or 'local'}_turns.jsonl")
            return Group1DayInterviewer(self.client, self.model, self.examples_folder, self.output_folder,
                                        threshold=self.threshold, max_follow_ups=self.max_follow_ups,
                                        max_events=self.max_events, llm_questions=self.llm_questions,
                                        log_file=log_file)

        from src.cltl.demo_chatbot.day_interviewer import DayInterviewer
        return DayInterviewer(self.client, self.model, self.examples_folder, self.output_folder,
                              part_of_day=(self.agent == "baseline_part"))
