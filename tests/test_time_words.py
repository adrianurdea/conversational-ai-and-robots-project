# GROUP 1: NEW FILE
"""Tests for time_words.py with the spoken times that went wrong in our chats and persona tests."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from group1.time_words import spoken_to_clock, has_clock_time

CASES = [
    # (words, cues, reference, expected)
    ("five past one", "signing contract", None, "13:05"),
    ("ten to two", "calling parents", "13:05", "13:50"),
    ("ten to eleven", "coffee break", "09:00", "10:50"),
    ("twenty-five to one", "lunch", "11:10", "12:35"),
    ("quarter past two", "self-study", "13:50", "14:15"),
    ("ten to four", "cycling to the supermarket", "14:15", "15:50"),
    ("at 5", "spinning class", "15:50", "17:00"),
    ("quarter past six", "cooking dinner", "17:00", "18:15"),
    ("at 8", "doing the dishes", "19:00", "20:00"),
    ("from half past eight", "watching a series", "20:00", "20:30"),
    ("five past ten", "messaging friends", "20:30", "22:05"),
    ("twenty to eleven", "going to sleep", "22:05", "22:40"),
    ("half past seven", "waking up", None, "07:30"),
    ("7:30", "", None, "07:30"),
    ("19:00", "", None, "19:00"),
    ("at six", "woke up", None, "06:00"),
    ("around 7 in the evening", "", None, "19:00"),
    ("8 pm", "", None, "20:00"),
    ("eight fifteen", "lecture", None, "08:15"),
    ("at noon", "", None, "12:00"),
    ("midnight", "", None, "00:00"),
    ("at nine o'clock", "lecture", None, "09:00"),
    ("at 7", "dinner", "13:00", "19:00"),
    # the afternoon: "at 8" right after 16:35 is the evening, "ten to eleven" after 14:05 is still the morning
    ("at 8", "dishes", "16:35", "20:00"),
    ("ten to eleven", "coffee break", "14:05", "10:50"),
    ("at 9", "", "13:00", "09:00"),
    ("twenty to eight", "showering", "14:05", "07:40"),   # Emma replay: the morning after the photo of 13:05
    # a baker (Youssef): the night
    ("half past three", "waking up", None, "03:30"),
    ("twenty to four", "quick breakfast", "03:35", "03:40"),
    ("five to four", "driving to the bakery", "03:50", "03:55"),
    ("twenty past five", "baking bread", "05:20", "05:20"),
    ("at two", "driving home", "13:55", "14:00"),
]

NOT_TIMES = ["for 45 minutes", "about two hours", "with 150 students", "with my sister", "", None, "a bit later"]


def test_spoken_times():
    wrong = []
    for words, cues, reference, expected in CASES:
        got = spoken_to_clock(words, cues, reference)
        if got != expected:
            wrong.append((words, cues, reference, expected, got))
    assert not wrong, wrong


def test_not_times():
    for words in NOT_TIMES:
        assert spoken_to_clock(words) is None, words


def test_has_clock_time():
    assert has_clock_time("I had breakfast at 8 with Lotte")
    assert has_clock_time("then a coffee break at ten to eleven")
    assert not has_clock_time("I had breakfast with Lotte in the kitchen")
    assert not has_clock_time("it took about 40 minutes")


def test_say_clock():
    from group1.time_words import say_clock
    assert say_clock("13:05") == "five past one"
    assert say_clock("08:00") == "eight"
    assert say_clock("15:50") == "ten to four"
    assert say_clock("10:47") == "10:47"
