"""Validate either input and dispatch to one engine under a pinned generation and date."""

from pydantic import ValidationError

from nbatools.data.data_source import data_generation_context
from nbatools.data.player_games import load_player_season
from nbatools.data.seasons import request_calendar
from nbatools.engine import EvidenceUnavailable, PlayerGameRequest
from nbatools.engine.page import GenerationChanged, Page, answer
from nbatools.engine.selection import UnsupportedOperation


def failure(status: int, code: str, detail: str) -> tuple[int, dict]:
    return status, {"ok": False, "error": code, "detail": detail}


def run_search(endpoint: str, body: dict) -> tuple[int, dict]:
    with request_calendar(), data_generation_context():
        if endpoint == "/structured-query" and set(body) == {"identities"}:
            return identities(body["identities"])
        notes = ()
        if endpoint == "/query":
            from nbatools.interpretation import Clarification, Unsupported, interpret

            if (
                set(body) != {"query"}
                or not isinstance(body["query"], str)
                or not body["query"].strip()
            ):
                return failure(422, "validation_error", "Supply one question.")
            try:
                request, notes = interpret(body["query"])
            except Clarification as exc:
                return failure(422, "clarification", str(exc))
            except Unsupported as exc:
                return failure(422, "unsupported", str(exc))
            page = Page(request=request)
        else:
            try:
                page = Page.model_validate(body if "request" in body else {"request": body})
            except ValidationError:
                return failure(
                    422,
                    "validation_error",
                    "Check the season, conditions, metric and page settings.",
                )
        try:
            result = answer(page)
            result["notes"] = [*notes, *result["notes"]]
            return 200, {"ok": True, "result": result}
        except GenerationChanged:
            return failure(
                409,
                "generation_changed",
                "Data changed. Rerun the question to see the latest version.",
            )
        except UnsupportedOperation as exc:
            return failure(422, "unsupported", str(exc))
        except EvidenceUnavailable:
            return failure(
                422, "missing_evidence", "The selected games or statistics lack verified coverage."
            )
        except IndexError:
            return failure(422, "validation_error", "That group is outside the result.")


def identities(scope) -> tuple[int, dict]:
    """Bounded public labels from this season's verified boxes for the builder."""
    if not isinstance(scope, dict) or set(scope) != {"season", "season_type"}:
        return failure(422, "validation_error", "Specify season and competition.")
    try:
        request = PlayerGameRequest(**scope, metric="pts", calculation="count")
        part = load_player_season(request.season, request.season_type)
    except (ValidationError, EvidenceUnavailable):
        return failure(422, "missing_evidence", "No roster for this competition.")
    labels = part.rows.sort_values("game_date")
    result = {"ok": True, "generation": part.generation}
    for key, cap in (("team", 40), ("player", 1200)):
        fields = [key + "_id", key + "_name"]
        if key == "team":
            fields.append("team_abbr")
        unique = labels[fields].drop_duplicates(fields[0], keep="last").sort_values(fields[1])
        if len(unique) > cap:
            return failure(422, "missing_evidence", "Too many identities in this competition.")
        result[key + "s"] = unique.rename(columns=lambda k: k.removeprefix(key + "_")).to_dict(
            "records"
        )
    return 200, result
