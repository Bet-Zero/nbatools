"""Express streak and rolling-window intent without inspecting any games."""

import re

from nbatools.interpretation.language import Clarification, unique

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
