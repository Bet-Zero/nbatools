"""Validate either input and dispatch to one engine under a pinned generation and date."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context

from pydantic import ValidationError

from nbatools.data.basketball import franchise_population
from nbatools.data.data_source import data_generation_context
from nbatools.data.player_games import CoverageGap, load_player_season
from nbatools.data.seasons import request_calendar
from nbatools.deadlines import remaining_query_work
from nbatools.engine import EvidenceUnavailable, PlayerGameRequest
from nbatools.engine.court import PasserEvidenceError
from nbatools.engine.exploration import BoxRequest, game_boxes
from nbatools.engine.models import MissingGroup
from nbatools.engine.page import GenerationChanged, Page, answer, resolved_request
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.study.models import StudyRequest
from nbatools.http.admission_control import (
    AdmissionRejected,
    validate_body_size,
    validate_json_budget,
)
from nbatools.notes import Note, note_info

# A dedicated thread reuses the same array allocation pool between calls.
# Each job retains its original admission slot, generation, clock and deadline.
_HISTORY = ThreadPoolExecutor(max_workers=1, thread_name_prefix="history")


def _serve_page(page: Page) -> dict:
    request = page.request
    if not isinstance(request, StudyRequest):
        years = int((request.end_season or request.season)[:4]) - int(request.season[:4]) + 1
        if request.subject != "player" or request.player_ids or years <= 8:
            return answer(page)

    def run():
        remaining_query_work()
        return answer(page)

    # The admission controller owns the external timeout. Wait here until the
    # job actually finishes so an expired request cannot free its slot early.
    return _HISTORY.submit(copy_context().run, run).result()


def failure(
    status: int, code: str, detail: str, *, clause=None, resolve_as=None
) -> tuple[int, dict]:
    response = {"ok": False, "error": code, "detail": detail}
    kind = {
        "clarification": "choice",
        "unsupported": "operation",
        "missing_evidence": "evidence",
        "generation_changed": "version",
    }.get(code)
    if clause:
        response["problem"] = {
            "kind": "choice" if code == "clarification" else "wording",
            "clause": clause,
            **({"resolve_as": resolve_as} if resolve_as else {}),
        }
    elif kind:
        response["problem"] = {"kind": kind}
    return status, response


def run_search(endpoint: str, body: dict) -> tuple[int, dict]:
    with request_calendar(), data_generation_context() as active:
        if endpoint == "/structured-query" and set(body) == {"identities"}:
            return identities(body["identities"])
        if endpoint == "/structured-query" and set(body) == {"box"}:
            try:
                box = BoxRequest.model_validate(body["box"])
                if box.generation != active:
                    return failure(409, "generation_changed", "Data changed. Rerun the question.")
                return 200, {"ok": True, **game_boxes(box)}
            except ValidationError:
                return failure(422, "validation_error", "Check game, season and data version.")
            except EvidenceUnavailable:
                return failure(
                    422, "missing_evidence", "No verified box for this game and competition."
                )
        notes = ()
        previous = None
        if endpoint == "/structured-query" and set(body) == {"interpret", "previous"}:
            from nbatools.interpretation.followup import refine

            try:
                previous = Page(request=body["previous"]).request
            except ValidationError:
                return failure(422, "validation_error", "Supply the previous resolved request.")
            body = {"interpret": body["interpret"]}
        preview = endpoint == "/structured-query" and set(body) == {"interpret"}
        if preview:
            body = {"query": body["interpret"]}
            if len(json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()) > 4096:
                return failure(422, "validation_error", "Shorten the question to 4 KiB.")
        if endpoint == "/query" or preview:
            from nbatools.interpretation import Clarification, Unsupported, interpret

            if (
                set(body) not in ({"query"}, {"query", "page_size"})
                or not isinstance(body["query"], str)
                or not body["query"].strip()
            ):
                return failure(422, "validation_error", "Supply one question.")
            size = body.get("page_size", 20)
            if type(size) is not int or not 1 <= size <= 50:
                return failure(422, "validation_error", "Choose a page size from 1 to 50.")
            try:
                if previous is None:
                    request, notes = interpret(body["query"])
                else:
                    request, notes = refine(previous, body["query"])
            except Clarification as exc:
                return failure(
                    422,
                    "clarification",
                    str(exc),
                    clause=getattr(exc, "clause", None),
                    resolve_as=getattr(exc, "resolve_as", None),
                )
            except Unsupported as exc:
                return failure(422, "unsupported", str(exc), clause=getattr(exc, "clause", None))
            page = Page(request=request, page_size=size)
        else:
            try:
                page = Page.model_validate(body if "request" in body else {"request": body})
            except ValidationError as exc:
                # Only expose deliberately public errors. Pydantic's union
                # diagnostics can contain request text and internal details.
                for issue in exc.errors(include_input=False, include_url=False):
                    error = issue.get("ctx", {}).get("error")
                    if isinstance(error, PasserEvidenceError):
                        return failure(422, "unsupported", str(error))
                return failure(
                    422,
                    "validation_error",
                    "Check the season, conditions, metric and page settings.",
                )
        # A first page is useful only if the same normalized request can be
        # drilled or paged. Reserve all navigation fields before doing the work.
        envelope = dict(
            request=resolved_request(page.request),
            generation=active,
            drill=1000000,
            offset=1000000,
            page_size=50,
        )
        if isinstance(page.request, StudyRequest):
            envelope["view"] = max((s.name for s in page.request.stages), key=len)
        try:
            validate_json_budget(envelope, structured=True)
            validate_body_size(
                len(json.dumps(envelope, separators=(",", ":")).encode()), "/structured-query"
            )
        except AdmissionRejected:
            return failure(
                422,
                "json_budget_exceeded",
                "The resolved search is too large to page. Use fewer conditions or IDs.",
            )
        if preview:
            return 200, dict(
                ok=True,
                request=envelope["request"],
                notes=notes,
                **({"note_info": note_info(notes)} if notes else {}),
                generation=active,
            )
        try:
            result = _serve_page(page)
            if notes:
                result["note_info"] = [
                    *note_info(notes),
                    *result.get("note_info", note_info(result["notes"])),
                ]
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
        except CoverageGap as exc:
            status, error = failure(422, "missing_evidence", str(exc))
            if len(exc.args) == 1 and isinstance(exc.args[0], Note):
                info = exc.args[0].info
                if info["code"] == "missing_boxes" and info.get("key") in ("team", "player"):
                    error["problem"]["missing_boxes"] = info["key"]
            return status, error
        except EvidenceUnavailable:
            return failure(
                422, "missing_evidence", "The selected games or statistics lack verified coverage."
            )
        except MissingGroup:
            return failure(422, "validation_error", "That group is outside the result.")


def identities(scope) -> tuple[int, dict]:
    """Bounded public labels from this season's verified boxes for the builder."""
    if not isinstance(scope, dict) or set(scope) != {"season", "season_type"}:
        return failure(422, "validation_error", "Specify season and competition.")
    try:
        request = PlayerGameRequest(**scope, metric="pts", calculation="count")
        part = load_player_season(request.season, request.season_type)
        teams = franchise_population(request.season)
    except (ValidationError, EvidenceUnavailable):
        return failure(422, "missing_evidence", "No roster for this competition.")
    labels = part.rows
    if request.season_type == "Playoffs":
        labels = labels[~labels.game_id.str.startswith("005")]
    players = (
        labels.sort_values("game_date")[["player_id", "player_name"]]
        .drop_duplicates("player_id", keep="last")
        .sort_values("player_name")
        .rename(columns={"player_id": "id", "player_name": "name"})
    )
    if len(teams) > 40 or len(players) > 1200:
        return failure(422, "missing_evidence", "Too many identities in this competition.")
    clubs = labels.groupby("player_id").team_abbr.unique()
    # Offer recognizable names for with/without questions from this same
    # directory read. Favor regulars who also missed games. This orders
    # suggestions only — it cannot establish overlap with a given player.
    totals = labels.groupby("team_abbr").game_id.nunique()
    rotation = labels.groupby(["team_abbr", "player_id"], as_index=False).agg(
        minutes=("minutes", "sum"), appearances=("game_id", "nunique")
    )
    missed = rotation.team_abbr.map(totals) - rotation.appearances
    rotation["weight"] = rotation.minutes * missed
    candidates = rotation[rotation.weight > 0].sort_values(
        ["weight", "player_id"], ascending=[False, True]
    )
    return 200, {
        "ok": True,
        "generation": part.generation,
        "players": players.to_dict("records"),
        "clubs": {str(pid): sorted(values) for pid, values in clubs.items()},
        "split_options": {
            club: group.player_id.head(3).tolist()
            for club, group in candidates.groupby("team_abbr")
        },
        "teams": sorted(teams.values(), key=lambda t: t["name"]),
    }
