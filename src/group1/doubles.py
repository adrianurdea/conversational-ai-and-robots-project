# GROUP 1: NEW FILE
"""Finds out whether two events, or two photos, are the same.

During the conversation, a new event with the label of an event the agent already has updates that event. Before the
day is saved, doubles are merged, because every double counts against the precision of the day. In the live test,
birdwatching was saved three times under three different labels.
"""
import re

from group1.checks import content_words
from group1.policy import to_minutes

# a shared common verb does not make two labels the same activity ("checking the bus" / "checking social media"),
# a shared noun or a less common verb does ("family reunion" / "reuniting child")
COMMON_VERBS = {"checking", "walking", "driving", "going", "having", "doing", "taking", "getting", "making",
                "working", "playing", "watching", "reading", "eating", "drinking", "meeting", "talking", "sitting"}


def is_same_label(label, other):
    """True if one label contains the other, e.g. 'interview' and 'job interview'."""
    if not label or not other:
        return False
    label, other = label.lower(), other.lower()
    return label == other or label in other or other in label


def label_stems(label):
    """The first 5 letters of the words that say what the activity is, e.g. {"famil", "reuni"} for "family reunion".
    Common verbs are left out, so "driving bus" gives an empty set."""
    return {word[:5] for word in content_words(label) if len(word) >= 4 and word not in COMMON_VERBS}


def is_double_label(label, other):
    """True if two labels name the same activity, e.g. "birdwatching" and "bird watching", "checking bus" and
    "checking the bus", or "family reunion" and "reuniting child"."""
    if not label or not other:
        return False
    squeezed = [re.sub(r"[^a-z]", "", value.lower()) for value in (label, other)]
    if squeezed[0] == squeezed[1] or is_same_label(label, other):
        return True
    if " ".join(sorted(content_words(label))) == " ".join(sorted(content_words(other))):
        return True  # only words such as "the", "a" or "his" differ
    return bool(label_stems(label) & label_stems(other))


def is_same_event(event, other):
    """True if both events are the same activity and start less than 30 minutes apart, or one of them has no time."""
    if not is_double_label(event.get("event_label") or "", other.get("event_label") or ""):
        return False
    if not event.get("start_time") or not other.get("start_time"):
        return True
    return abs(to_minutes(event["start_time"]) - to_minutes(other["start_time"])) <= 30


def is_same_picture(text, other):
    """True if two descriptions of the image model share most of their words. The camera sends a new picture every
    20 seconds, mostly of the same scene."""
    words = set(re.findall(r"[a-z]+", text.lower()))
    other_words = set(re.findall(r"[a-z]+", other.lower()))
    if not words or not other_words:
        return False
    return len(words & other_words) / len(words | other_words) > 0.35
