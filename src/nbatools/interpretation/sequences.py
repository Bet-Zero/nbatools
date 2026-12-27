"""Express streak and rolling-window intent without inspecting any games."""

import re
from dataclasses import dataclass

from nbatools.interpretation.language import Clarification, Resolver, unique
from nbatools.interpretation.logic import compile_conditions
from nbatools.interpretation.measures import COMPARISON, NUMBER, STAT, extract_conditions
from nbatools.interpretation.subjects import window_subject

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
    text, consecutive = re.subn(
        r"\b(?:consecutive|straight) ((?:double|triple)_double)\b", r"streaks of \1", text
    )
    if not re.search(rf"\b{_RUN}\b", text):
        return text, {}, None
    text, implicit = re.subn(
        rf"\b((?:longest|active|current|ongoing) )fg3m (?={_RUN}\b)", r"\g<1>1+ fg3m ", text
    )
    if implicit:
        notes.append("A 3PM streak requires at least one made three in each appearance.")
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
    if consecutive and not lengths:
        lengths.append(2)
        notes.append("Consecutive achievements require at least two appearances in a row.")
    if lengths:
        notes.append("Count each maximal run at least this long once.")
    return text, dict(sequence=sequence), unique(lengths, "Choose one minimum streak length.")


_WITHIN = r"in|over|during|of|from|within|among"
_NAMED = re.compile(rf"\b({_WITHIN}) (?=\S)")
_RECENT = re.compile(
    rf"\b(?:(?P<within>{_WITHIN}) (?:(?:his|their|the) )?)?"
    r"(?P<order>first|last|most recent|past) (?:(?P<count>\d+) )?"
    r"(?:(?P<qualifier>such|qualifying|matching|original) )?"
    r"(?:(?P<venue>home|road|away|neutral) )?"
    rf"(?:(?P<event>(?:(?:{COMPARISON}) )?{NUMBER}\+? {STAT}|triple_double|double_double) )?"
    r"(?P<unit>games?|appearances?|gp|meetings?|wins?|loss|losses)\b"
)


# A new question or assertion describes results inside the selected games.
# A trailing noun modifier ("games with ...", "wins against ...") defines them.
_CLAUSE = re.compile(
    r"\b(?:how many|which|what|who|except|excluding|outside of)\b|"
    r"^(?:(?:in|of|the) )*(?:were|was|did|do|does|have|has|are|is)\b"
)


@dataclass(frozen=True)
class Window:
    count: int
    population: list[dict]
    original: bool
    first: bool

    def compile(self, text: str, predicates: list[dict]):
        """Bind the two scopes only after all names and game conditions resolve."""
        before, start, rest = text.partition("@recent")
        modifier, end, after = rest.partition("@end")
        if not start or not end:
            raise Clarification("Separate the recent games from the conditions to check.")
        outer_words, outer = compile_conditions(before + " " + after, predicates)
        inner_words, inner = compile_conditions(modifier, predicates)
        cut = {"first" if self.first else "last": self.count}
        if self.original:
            steps = [*self.population, *inner, cut, *outer]
        else:
            steps = [*self.population, *outer, *inner, cut]
        return [*outer_words, *inner_words], [*outer, *inner], steps


def extract_window(text: str, notes: list[str], resolver: Resolver | None = None):
    # A trailing number after "in his last" denotes games, not calendar days.
    text = re.sub(r"\b((?:first|last|past) \d+)(?=$| in\b)", r"\1 games", text.strip())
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
    before = text[: m.start()].rstrip()
    within = m["within"]
    if not within and resolver:
        # "Wins in Lee’s last five games" uses the same original five
        # as "wins in his last five games". Keep the subject in place for
        # normal identity resolution. "Lee in wins last five" is different.
        links = list(_NAMED.finditer(before))
        if links and window_subject(before[links[-1].end() :], resolver):
            within = links[-1][1]
    tail = text[m.end() :].strip()
    clause = _CLAUSE.search(tail)
    explicit = m["qualifier"] == "original" or (
        not clause and not m["qualifier"] and within in {"within", "among", "of"}
    )
    original = explicit or bool(clause) or bool(within)
    split = clause.start() if clause else len(tail)
    if explicit:
        split = 0
    if m["within"] and re.search(r"\b\d+\+$", before):
        before += " pts"
        notes.append("Unlabelled scoring threshold interpreted as points.")
    # Preserve attachment through identity resolution. User-supplied @ tokens
    # are rejected before any internal markers are created.
    text = f"{before} @recent {tail[:split]} @end {tail[split:]}"
    return text, Window(int(m["count"] or 1), steps, original, m["order"] == "first")
