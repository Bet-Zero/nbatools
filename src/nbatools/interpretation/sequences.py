"""Express streak and rolling-window intent without inspecting any games."""

import re
from dataclasses import dataclass

from nbatools.interpretation.language import Clarification, unique
from nbatools.interpretation.logic import compile_conditions
from nbatools.interpretation.measures import COMPARISON, NUMBER, STAT, extract_conditions

_RUN = r"(?:streaks?|runs?)"
_ROLLING = r"(?:rolling|stretches|stretch|windows?|spans?)"
_LENGTH = re.compile(r"\b(\d+) games?\b")


def extract_sequence(text: str, notes: list[str]):
    """Keep the event as a normal condition. A run counts adjacent successes."""
    if re.search(rf"\b{_ROLLING}\b", text):
        widths = list(_LENGTH.finditer(text))
        if len(widths) != 1 or re.search(rf"\b{_RUN}\b", text):
            raise Clarification("Give a single stretch length in games.")
        width = int(widths[0][1])
        text = _LENGTH.sub(" ", text)
        overlap = not re.search(r"\b(?:non overlapping|nonoverlapping|without overlap)\b", text)
        text = re.sub(
            rf"\b(?:over (?:a |the )?)?(?:{_ROLLING}|non overlapping|nonoverlapping|"
            r"without overlap|overlapping|consecutive)\b",
            " ",
            text,
        )
        text = re.sub(r"\bhottest\b", "highest", text)
        text = re.sub(r"\bcoldest\b", "lowest", text)
        return text, dict(sequence="rolling", width=width, overlap=overlap), None
    text = re.sub(r"\b(?:most|longest) (?:straight|consecutive)\b", "longest streak of", text)
    if not re.search(rf"\b{_RUN}\b", text):
        return text, {}, None
    if re.search(r"\bhow many (?:teams|players)\b", text):
        raise Clarification("Choose a run count per team or per player.")
    count = bool(re.search(r"\b(?:how many|count|number of)\b", text))
    longest = bool(re.search(r"\blongest\b", text))
    current = bool(re.search(r"\b(?:current|active|ongoing)\b", text))
    if count and (current or longest):
        raise Clarification("Do you want a streak length or a count of separate runs?")
    sequence = "run_count" if count else "current" if current else "longest" if longest else "runs"
    if current and longest:
        text += " highest"
    if not longest and not current and not count and re.search(r"\b(?:streak|run)\b", text):
        raise Clarification("Choose a current or longest streak, or list all streaks.")
    lengths = []
    if re.search(r"\b(?:winning|losing|wins?|losses|loss)\b", text):
        text = re.sub(r"\bwinning\b", "wins", text)
        text = re.sub(r"\blosing\b", "losses", text)
        if not re.search(r"\bplayers?\b", text):
            text += " teams"
    text = re.sub(
        rf"\b(?:all )?{_RUN}\b|\b(?:longest|current|active|ongoing|number of)\b", " ", text
    )

    def length(m):
        lengths.append(int(m[1]))
        return " "

    text = _LENGTH.sub(length, text)
    if lengths:
        notes.append("Count each maximal run at least this long once.")
    return text, dict(sequence=sequence), unique(lengths, "Choose one minimum streak length.")


_RECENT = re.compile(
    r"\b(?:(?P<within>in|over|during|of|from|within|among) (?:(?:his|their|the) )?)?"
    r"(?:last|most recent|past) (?:(?P<count>\d+) )?"
    r"(?:(?P<qualifier>such|qualifying|matching|original) )?"
    r"(?:(?P<venue>home|road|away|neutral) )?"
    rf"(?:(?P<event>(?:(?:{COMPARISON}) )?{NUMBER}\+? {STAT}|triple_double|double_double) )?"
    r"(?P<unit>games?|appearances?|gp|meetings?|wins?|loss|losses)\b"
)


@dataclass(frozen=True)
class Window:
    count: int
    population: list[dict]
    original: bool

    def apply(self, conditions: list[dict]) -> list[dict]:
        """The event in 'last five wins' always precedes the chronological cut."""
        last = {"last": self.count}
        if self.original:
            return [*self.population, last, *conditions]
        return [*self.population, *conditions, last]


def extract_window(text: str, notes: list[str]):
    # A trailing number after "in his last" denotes games, not calendar days.
    text = re.sub(r"\b((?:last|past) \d+)(?=$| in\b)", r"\1 games", text.strip())
    matches = list(_RECENT.finditer(text))
    if not matches:
        return text, None
    if len(matches) > 1:
        raise Clarification("Choose one recent-game window.")
    m = matches[0]
    if not m["count"] and m["unit"] not in {"game", "appearance", "meeting", "win", "loss"}:
        raise Clarification("How many recent games?")
    _, steps = compile_conditions(f"{m['venue'] or ''} {m['unit']}", [])
    if event := m["event"]:
        if event in {"double_double", "triple_double"}:
            event = "1+ " + event
        marker, filters = extract_conditions(event)
        if marker != "!":
            raise Clarification("Identify the threshold for those recent games.")
        steps.extend(filters)
    original = m["qualifier"] == "original" or (m["within"] is not None and not m["qualifier"])
    before = text[: m.start()].rstrip()
    if m["within"] and re.search(r"\b\d+\+$", before):
        before += " pts"
        notes.append("Unlabelled scoring threshold interpreted as points.")
    return before + " " + text[m.end() :], Window(int(m["count"] or 1), steps, original)
