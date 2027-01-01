"""Stable annotations on existing explanations.

Keep str equality, deduplication, display and old clients unchanged. Annotate at
the decision that produced the message, before paging, combining stages or
adding interpretation notes. Never reverse-engineer a proof from the wording.
"""

from collections.abc import Iterable
from typing import Self

SubjectCounts = tuple[tuple[int, int], ...]


class Note(str):
    def __new__(
        cls,
        code: str,
        text: str,
        *,
        count: int | None = None,
        key: str | None = None,
        player_id: int | None = None,
        by_subject: SubjectCounts | None = None,
    ) -> Self:
        message = super().__new__(cls, text)
        message.info = {"code": code}
        if count is not None:
            message.info["count"] = int(count)
        if key is not None:
            message.info["key"] = str(key)
        if player_id is not None:
            message.info["player_id"] = int(player_id)
        if by_subject is not None:
            message.info["by_subject"] = by_subject
        return message

    info: dict[str, str | int | SubjectCounts]

    def __getnewargs__(self):
        # DataFrame attrs and result dataclasses may copy these strings.
        return self.info["code"], str(self)


def without_default_season(notes: Iterable[str]) -> list[str]:
    """The final answer supplies its own seasons. Retain all other explanations."""
    return [n for n in notes if not (isinstance(n, Note) and n.info["code"] == "default_season")]


def missing_boxes(subject: str) -> Note:
    return Note(
        "missing_boxes",
        f"No boxes for selected {subject} IDs in this season and competition.",
        key=subject,
    )


def note_info(notes: Iterable[str]) -> list[dict | None]:
    """One entry per note. Preserve unknown messages and their positions."""
    return [text.info if isinstance(text, Note) else None for text in notes]
