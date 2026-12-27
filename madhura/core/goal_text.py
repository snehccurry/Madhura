"""Reading a goal typed in one line, such as ``Call Riya 15:00 30m`` (no Qt, no database).

Only things that can't mean anything else are understood; everything else stays in the title:

* a time: ``15:00``, ``3pm``, ``3:30 pm``, with or without "at"; ``15:00-15:45`` also gives the length;
* a length: ``30m``, ``45 min``, ``1h``, ``1h 30m``, ``1.5 hours``, with or without "for";
* a person: ``@Riya``, ``with Riya``, or the name of somebody already on another goal. A name at the
  end or in front ("@Riya lunch") leaves the title, one inside the sentence stays: "Gift for @Riya's
  birthday" is about Riya;
* a project: ``#Thesis``.

Two times or two lengths in one line are not guessed at: both stay in the title. The page shows what
was understood before anything is saved, and every part can be turned off (*ignore*).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass

__all__ = ["QuickGoal", "MAX_MINUTES", "PARTS", "parse_goal"]

#: The longest length a goal can have (same as a focus session).
MAX_MINUTES = 240
#: The parts that can be understood, in the order they are shown.
PARTS = ("at", "minutes", "person", "project")

_CLOCK = r"(?:(?:[01]?\d|2[0-3]):[0-5]\d(?:\s?[ap]\.?m\.?)?|(?:1[0-2]|0?[1-9])\s?[ap]\.?m\.?)"
_BEFORE = r"(?<![\w:.,@#/-])"
_AFTER = r"(?![\w:/-]|[.,]\d)"
_RANGE = re.compile(rf"{_BEFORE}(?:from\s+)?({_CLOCK})\s?(?:-|–|—|to|until)\s?({_CLOCK}){_AFTER}", re.IGNORECASE)
_TIME = re.compile(rf"{_BEFORE}(?:at\s+|@\s?)?({_CLOCK}){_AFTER}", re.IGNORECASE)
_MIN = r"(?:m|min|mins|minutes?)"
_LENGTH = re.compile(
    rf"{_BEFORE}(?:for\s+)?(?:"
    rf"(?P<h>\d{{1,2}}(?:[.,]\d{{1,2}})?)\s?(?:h|hrs?|hours?)(?:(?P<hm>[0-5]\d)|\s?(?P<hm2>[0-5]?\d)\s?{_MIN})?"
    rf"|(?P<m>\d{{1,3}})(?:m|\s?(?:min|mins|minutes?))"
    rf"){_AFTER}",
    re.IGNORECASE,
)
_PROJECT = re.compile(r"(?<!\S)#([^\W\d_][\w-]*)")
_NAME = r"(?:(?:Dr|Mr|Mrs|Ms|Prof)\.?\s(?![a-z]))?[^\W\d_][\w'’-]*"
_AT_PERSON = re.compile(rf"(?<!\S)@({_NAME})")
_WITH = re.compile(r"(?<!\S)with\s+", re.IGNORECASE)
_OF = re.compile(r"['’]s?$")
#: What may follow a name that ends the line.
_CLOSING = " .,;!"
#: What follows a name in front that belongs to it ("@Riya and Sam lunch", "@Riya is coming").
_GOES_ON = re.compile(r"[&+/@]|(?:and|or|with|is|isn['’]t|was|has|will|can|comes|wants)\b", re.IGNORECASE)


@dataclass(frozen=True)
class QuickGoal:
    """What one typed line means. Parts that weren't there are None."""

    title: str
    at: str | None = None
    minutes: int | None = None
    person: str | None = None
    project: str | None = None

    def found(self) -> tuple[str, ...]:
        """Names of the parts that were understood (see :data:`PARTS`)."""
        return tuple(part for part in PARTS if getattr(self, part) is not None)


def _to_minutes(clock: str) -> int | None:
    match = re.fullmatch(r"(\d{1,2})(?::(\d\d))?\s?(?:([ap])\.?m\.?)?", clock.strip(), re.IGNORECASE)
    if match is None:
        return None
    hour, minute, half = int(match[1]), int(match[2] or 0), (match[3] or "").lower()
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "p" else 0)
    return hour * 60 + minute


def _cut(text: str, start: int, end: int) -> str:
    return f"{text[:start].rstrip()} {text[end:].lstrip()}".strip()


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip(" \t,;-–—")


def _length(match: re.Match[str]) -> int | None:
    if match["m"] is not None:
        minutes = int(match["m"])
    else:
        minutes = round(float(match["h"].replace(",", ".")) * 60) + int(match["hm"] or match["hm2"] or 0)
    return minutes if 1 <= minutes <= MAX_MINUTES else None


def _take_time(text: str) -> tuple[str, str | None, int | None]:
    ranges = list(_RANGE.finditer(text))
    if len(ranges) == 1:
        start, end = _to_minutes(ranges[0][1]), _to_minutes(ranges[0][2])
        if start is not None and end is not None:
            span = (end - start) % (24 * 60)
            rest = _cut(text, *ranges[0].span())
            if 1 <= span <= MAX_MINUTES and not _TIME.search(rest):
                return rest, f"{start // 60:02d}:{start % 60:02d}", span
        return text, None, None
    times = list(_TIME.finditer(text))
    if ranges or len(times) != 1:
        return text, None, None
    minutes = _to_minutes(times[0][1])
    if minutes is None:
        return text, None, None
    return _cut(text, *times[0].span()), f"{minutes // 60:02d}:{minutes % 60:02d}", None


def _known(text: str, people: Iterable[str]) -> str | None:
    """The longest of *people* that *text* starts with (whole words, any case)."""
    best = None
    for name in people:
        if name and text[: len(name)].casefold() == name.casefold() and not text[len(name) : len(name) + 1].isalnum():
            if best is None or len(name) > len(best):
                best = name
    return best


def _take_person(text: str, people: Collection[str]) -> tuple[str, str | None]:
    for match in _AT_PERSON.finditer(text):
        words = text[match.start(1) :]
        name = _known(words, people) or _OF.sub("", match[1])
        before, after = text[: match.start()], words[len(name) :]
        if not after.strip(_CLOSING):
            return before, name
        # "@Riya lunch" is lunch, with Riya; "@Riya Sen lunch" can be a longer name and keeps its words
        goal = after.lstrip()
        # (not when the full name is known, or when there is one word after a known name)
        known = _known(words, people)
        whole = known is not None and (" " in known or len(goal.split()) == 1)
        surname = goal[:1].isupper() and not re.match(r"[A-Z]{2,}\b", goal) and not whole
        cut = not before.strip() and goal != after and not surname and not _GOES_ON.match(goal)
        return (after if cut else before + words), name
    for match in _WITH.finditer(text):
        rest = text[match.end() :]
        known = _known(rest, people)
        if known is None:
            word = re.match(_NAME, rest)
            if word is None or not word[0][0].isupper():
                continue
            known = _OF.sub("", word[0])
            second = re.match(r"\s([^\W\d_][\w'’-]*)\s*$", rest[len(known) :])
            if second and second[1][0].isupper():
                known = f"{known} {second[1]}"
        title = text[: match.start()]
        # "Lunch with Riya" is Lunch, with Riya; "Talk with Riya about rent" keeps its words
        at_end = not rest[len(known) :].strip(_CLOSING)
        return (title if at_end and _tidy(title) else text), known
    for name in sorted(people, key=len, reverse=True):
        # "Call Riya": somebody the user already plans with, written with the same capitals
        if name and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text):
            return text, name
    return text, None


def parse_goal(text: str, people: Collection[str] = (), ignore: Collection[str] = ()) -> QuickGoal:
    """What the typed line *text* means. *people* are the names already in use; parts named in
    *ignore* are not looked for, so their words stay in the title."""
    rest = " ".join((text or "").split())
    at: str | None = None
    minutes: int | None = None
    person: str | None = None
    project: str | None = None
    if "at" not in ignore:
        rest, at, minutes = _take_time(rest)
        if minutes is not None and "minutes" in ignore:
            minutes = None
    if "minutes" not in ignore:
        lengths = list(_LENGTH.finditer(rest))
        if len(lengths) == 1 and (length := _length(lengths[0])) is not None and minutes is None:
            rest, minutes = _cut(rest, *lengths[0].span()), length
    if "project" not in ignore and (tag := _PROJECT.search(rest)) is not None:
        rest, project = _cut(rest, *tag.span()), tag[1]
    if "person" not in ignore:
        rest, person = _take_person(rest, people)
    return QuickGoal(_tidy(rest), at, minutes, person, project)
