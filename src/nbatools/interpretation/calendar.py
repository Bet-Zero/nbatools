"""Resolve calendar dates and season ranges against one Detroit request day."""

import re
from calendar import month_abbr, month_name, monthrange
from datetime import date, timedelta

from nbatools.data.seasons import EARLIEST_SEASON, int_to_season, season_for_date, today
from nbatools.interpretation.language import Clarification, _matching_step, unique
from nbatools.interpretation.measures import STAT

_DAY = timedelta(days=1)
_YEAR = r"(?:19|20)\d\d"
_SEASON = rf"(?:(?:this|current|last|previous) season|{_YEAR}(?:-(?:\d{{2}}|\d{{4}}))?)"
_SPAN = re.compile(
    rf"\b(?:{_SEASON}|career|all time|(?:last|past|most recent) \d+ seasons?|\d{{10}})\b"
)
_COMPETITION = re.compile(r"\b(?:regular season|postseason|playoffs?)\b")
_MONTHS = {"sept": 9}
for names in (month_abbr, month_name):
    _MONTHS.update({name.lower(): index for index, name in enumerate(names) if index})
_MONTH = "|".join(_MONTHS)
_DATE = re.compile(
    rf"\b(?:{_YEAR}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}/\d{{1,2}}/{_YEAR}|"
    rf"(?:{_MONTH})(?: \d{{1,2}}(?:st|nd|rd|th)?\b(?!\+| {STAT}\b))?(?: (?:of )?{_YEAR}(?!-))?|"
    r"today|yesterday|(?:this|last|previous) (?:month|week)|(?:last|past) \d+ (?:days?|weeks?))\b"
)
_DATES = re.compile(
    r"\b(?:(since|through|thru|until|before|after|from|between|as of|on) )?"
    r"(day@\d+)(?: (through|to|thru|until|and|-) (day@\d+))?\b"
)


_HISTORY = re.compile(
    rf"\b(?:career|all time|nba history|since {_SEASON}|{_SEASON} (?:through|to|thru) {_SEASON}"
    r"|(?:last|past|most recent) \d+ seasons?|by (?:season|decade)|"
    r"(?:in|for) (?:a|1) (?:single )?season)\b"
)
_RECURRING = re.compile(
    rf"\b(?:(?:in|on|during) ({_MONTH})"
    rf"(?: (\d{{1,2}})(?:st|nd|rd|th)?\b(?!\+| {STAT}\b))?"
    r"|on christmas(?: day)?|christmas day)"
    rf"\b(?! (?:of )?(?:{_YEAR}|\d{{1,2}}(?:st|nd|rd|th)?\b))"
)


def repeating_calendar(text, steps, *, history=False):
    """Keep recurring dates over a history distinct from continuous ranges."""
    text = re.sub(r"\bby calendar (month|day)\b", r"by calendar_\1", text)
    if not history and not _HISTORY.search(text):
        return text
    from nbatools.engine.models import Context

    # An attributive month is also recurring ("December record since 2010").
    text = re.sub(
        rf"(?<!in )(?<!on )(?<!during )(?<!since )(?<!before )(?<!after )"
        rf"\b({_MONTH}) (?=records?\b|ppg\b|averages?\b|stats\b)",
        r"in \1 ",
        text,
    )

    def calendar(m):
        if re.search(
            r"\b(?:since|until|after|before|through|between|from|to) $", text[: m.start()]
        ):
            return m[0]
        _matching_step(text, *m.span())
        if re.match(r" (?:through|thru|to|and|until)\b", text[m.end() :]):
            raise Clarification("Choose one recurring month or date, or give a dated range.")
        month = _MONTHS[m[1]] if m[1] else 12
        if m[1] and not m[2]:
            steps.append(Context(field="calendar_month", value=month_name[month]))
        else:
            try:
                day = date(2000, month, int(m[2] or 25))
            except ValueError as exc:
                raise Clarification("Check the recurring month and day.") from exc
            steps.append(Context(field="calendar_day", value=day.strftime("%m-%d")))
        return " "

    return _RECURRING.sub(calendar, text)


def _year(token: str, current: int, *, since=False) -> int:
    if token.endswith("season"):
        return current - int(token.startswith(("last", "previous")))
    if len(token) == 4:
        return int(token) - (0 if since else 1)
    year = int(token[:4])
    if not str(year + 1).endswith(token[5:]):
        raise Clarification("Which season? Use consecutive years such as 2025–26.")
    return year


def _seasons(text: str, current: int, latest: int, notes: list[str]):
    spans = []

    def selected(m):
        prefix, first, link, last = m.groups()
        start = _year(first, current, since=prefix == "since")
        if len(first) == 4:
            notes.append(f"{first} refers to the {int_to_season(start)} season.")
        if last:
            if link == "and" and prefix != "between":
                raise Clarification("Give a range of seasons using through.")
            end = _year(last, current)
        elif prefix == "between":
            raise Clarification("Give both endpoints of the season range.")
        else:
            end = latest if prefix == "since" else start
        spans.append((start, end))
        return " "

    def relative(m):
        if m[1]:
            start = latest - int(m[1]) + 1
        else:
            start = int(EARLIEST_SEASON[:4])
            notes.append(f"Career and all-time coverage begins in {EARLIEST_SEASON}.")
        spans.append((start, latest))
        return " "

    text = re.sub(
        rf"\b(?:(since|from|between) )?({_SEASON})(?: (to|through|thru|and|-) ({_SEASON}))?\b",
        selected,
        text,
    )
    text = re.sub(
        r"\b(?:(?:last|past|most recent) (\d+) seasons?|career|all time)\b", relative, text
    )
    if len(spans) > 1:
        raise Clarification("Choose one season or a continuous season range.")
    return text, spans[0] if spans else None


def _period(token: str, now: date, anchor: int, playoffs: bool) -> tuple[date, date]:
    """Return inclusive whole dates, including entire named months."""
    if token in {"today", "yesterday"}:
        day = now if token == "today" else now - _DAY
        return day, day
    if token.endswith(("week", "month")) and not re.search(r"\d", token):
        first = now.replace(day=1) if token.endswith("month") else now - _DAY * now.weekday()
        if token.startswith("this"):
            return first, now
        end = first - _DAY
        return (end.replace(day=1) if token.endswith("month") else end - 6 * _DAY), end
    if token.startswith(("last ", "past ")):
        duration = int(token.split()[1]) * (7 if "week" in token else 1)
        if not 0 < duration <= 35 * 366:
            raise Clarification("Choose a positive number of calendar days or weeks.")
        return now - (duration - 1) * _DAY, now
    if token[0].isnumeric():
        if "/" in token:
            month, day, year = map(int, token.split("/"))
        else:
            year, month, day = map(int, token.split("-"))
        return date(year, month, day), date(year, month, day)
    month = _MONTHS[token.split()[0]]
    numbers = [int(n) for n in re.findall(r"\d+", token)]
    if numbers and numbers[-1] > 1000:
        year = numbers.pop()
    else:
        # October occurred twice in 2019–20. The regular-season opener
        # belongs to the first October and the Finals to the second.
        late = season_for_date(date(anchor + 1, month, 1)) == int_to_season(anchor)
        year = anchor + int(late and (playoffs or month < 10))
    first = date(year, month, numbers[0] if numbers else 1)
    return first, first if numbers else first.replace(day=monthrange(year, month)[1])


def _bounds(match, tokens, now, span, latest, playoffs):
    prefix, _, link, _ = match.groups()
    anchor = span[0] if span else latest
    if (
        span
        and span[0] != span[1]
        and any(token.split()[0] in _MONTHS and not re.search(_YEAR, token) for token in tokens)
    ):
        raise Clarification("Include the year of each calendar date across multiple seasons.")
    if len(tokens) == 2 and not span:
        # "November through January 2025" shares a basketball season.
        for token in tokens:
            if re.search(_YEAR, token):
                anchor = int(season_for_date(_period(token, now, anchor, playoffs)[0])[:4])
                break
    start, end = _period(tokens[0], now, anchor, playoffs)
    if link:
        if (link == "and") != (prefix == "between") or prefix not in (None, "from", "between"):
            raise Clarification("Give a calendar range using from and through.")
        return start, _period(tokens[1], now, span[1] if span else anchor, playoffs)[1]
    if prefix == "between":
        raise Clarification("Give two calendar dates.")
    if prefix in {"through", "thru", "as of", "until"}:
        return None, end
    if prefix == "before":
        return None, start - _DAY
    if prefix in {"since", "from", "after"}:
        if not span and start > now and not re.search(_YEAR, tokens[0]):
            start, end = _period(tokens[0], now, anchor - 1, playoffs)
        return (end + _DAY if prefix == "after" else start), None
    return start, end


def extract_calendar(text: str, notes: list[str], game_ids: list[str], *, historical=False):
    now = today()
    current = int(season_for_date(now)[:4])
    competitions = [
        "Regular Season" if m[0] == "regular season" else "Playoffs"
        for m in _COMPETITION.finditer(text)
    ]
    competitions.extend(
        "Playoffs" if gid.startswith("004") else "Regular Season" for gid in game_ids
    )
    competition = unique(competitions, "Choose regular season or playoffs.", "Regular Season")
    if not competitions:
        notes.append("Regular season by default.")
    latest = current
    playoffs = competition == "Playoffs"
    if playoffs and (now.year == current or now.month < 4):
        latest -= 1
    if re.search(r"\ball time\b", text) and re.search(rf"\bsince {_SEASON}\b", text):
        text = re.sub(r"\ball time\b", "", text)
        notes.append("The explicit start season bounds the history.")
    text = _COMPETITION.sub(" ", text)
    tokens = []

    def remember(match):
        tokens.append(match[0])
        return f"day@{len(tokens)}"

    text = re.sub(
        r"\b(on|before|through|since|after) christmas(?: day)?\b|\bchristmas day\b",
        lambda m: ((m[1] + " ") if m[1] else "") + "december 25",
        text,
    )
    text = _DATE.sub(remember, text)
    text = re.sub(
        r"\b(?:over|across) (?:the )?(?=day@|(?:past|last) \d+ seasons?\b|(?:his )?career\b)",
        " ",
        text,
    )
    if re.search(rf"\b{_YEAR}\+? {STAT}\b", text):
        raise Clarification(
            "State the season as two years and give single-game filters separately."
        )
    text, span = _seasons(" ".join(text.split()), current, latest, notes)
    first = last = None
    if tokens:
        match = _DATES.search(text)
        if not match or len(tokens) != (2 if match[3] else 1):
            raise Clarification("Give a single date or one continuous calendar period.")
        try:
            first, last = _bounds(match, tokens, now, span, latest, playoffs)
        except Clarification:
            raise
        except (OverflowError, ValueError) as exc:
            raise Clarification("Check the calendar day and date range.") from exc
        text = _DATES.sub(" ", text)
        inferred = tuple(int(season_for_date(day)[:4]) for day in (first or last, last or first))
        if first and not last and not span:
            inferred = (inferred[0], latest)
        if span and (inferred[0] < span[0] or inferred[1] > span[1]):
            raise Clarification("Choose calendar dates within the requested season range.")
        span = span or inferred
    if game_ids:
        # NBA game IDs encode the competition and two-digit season start.
        years = [int(gid[3:5]) for gid in game_ids]
        years = [y + (1900 if y >= 96 else 2000) for y in years]
        if span and (min(years) < span[0] or max(years) > span[1]):
            raise Clarification("Check the season or game IDs.")
        span = span or (min(years), max(years))
    if not span and historical:
        notes.append(f"Using available history from {EARLIEST_SEASON}.")
        span = int(EARLIEST_SEASON[:4]), latest
    if not span:
        notes.append(f"Default season: {int_to_season(latest)}.")
        span = latest, latest
    start, end = span
    if end < start or end - start > 34 or first and last and first > last:
        raise Clarification("Choose a chronological range of up to 35 seasons.")
    return " ".join(text.split()), dict(
        season=int_to_season(start),
        end_season=int_to_season(end) if start != end else None,
        season_type=competition,
        start_date=first,
        end_date=last,
    )
