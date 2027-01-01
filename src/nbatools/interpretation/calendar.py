"""Resolve calendar dates and season ranges against one Detroit request day."""

import re
from calendar import month_abbr, month_name, monthrange
from datetime import date, timedelta

from nbatools.data.seasons import EARLIEST_SEASON, int_to_season, season_for_date, today
from nbatools.interpretation.language import Clarification, unique
from nbatools.interpretation.measures import STAT, canonicalize
from nbatools.notes import Note

_DAY = timedelta(days=1)
_YEAR = r"(?:19|20)\d\d"
_SEASON = rf"(?:(?:this|current|last|previous) season|{_YEAR}(?:-(?:\d{{2}}|\d{{4}}))?)"
_COMPETITION = re.compile(r"\b(?:regular season|postseason|playoffs?)\b")
_MONTHS = {"sept": 9}
for names in (month_abbr, month_name):
    _MONTHS.update({name.lower(): index for index, name in enumerate(names) if index})
_MONTH = "|".join(_MONTHS)
_DAY_NUMBER = r"\d{1,2}(?:st|nd|rd|th)?"
_MONTH_DAY = re.compile(rf"(?:{_MONTH}) {_DAY_NUMBER}")
_DATE_LINK = r"since|through|thru|until|before|after|from|between|as of|on"
_DATE = re.compile(
    rf"\b(?:{_YEAR}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}/\d{{1,2}}/{_YEAR}|"
    rf"christmas day(?: {_YEAR}(?!-))?|"
    rf"(?:{_MONTH})(?: {_DAY_NUMBER}\b(?!\+| {STAT}\b))?(?: (?:of )?{_YEAR}(?!-))?|"
    r"today|yesterday|(?:this|last|previous) (?:month|week)|(?:last|past) \d+ (?:days?|weeks?))\b"
)
CALENDAR_SCOPE = re.compile(
    rf"(?:the )?(?:{_SEASON}\b|{_COMPETITION.pattern}|{_DATE.pattern}|christmas\b)"
)
_DATES = re.compile(
    rf"\b(?:({_DATE_LINK}) )?"
    r"(day@\d+)(?: (through|to|thru|until|and|-) (day@\d+))?\b"
)
_MONTH_THEN_DAY = re.compile(rf"\b({_MONTH}) the ({_DAY_NUMBER})\b")
_DAY_THEN_MONTH = re.compile(
    rf"(^|(?:\b(?:{_DATE_LINK}|to|and|scores?|for) ))(?:the )?({_DAY_NUMBER}) "
    rf"(?:of )?({_MONTH})\b"
)
_SHORT_DATE = re.compile(rf"(^|\b(?:{_DATE_LINK}|scores?|for) )(\d{{1,2}})/(\d{{1,2}})\b(?!/)")
_SHOT_LINE = re.compile(
    r"(?:fgs?|3pts?|3p|fts?|fg3?[ma]|ft[ma]|(?:fg3?|ft|efg|ts)_pct|"
    r"shots?|shooting|attempts?|from (?:the )?(?:field|floor|line|3|deep|downtown)|"
    r"(?:from )?(?:beyond|behind) the arc|at the (?:line|rim))\b"
)
_DAY_IN_YEAR = re.compile(
    rf"\b({_MONTH_DAY.pattern}) in ({_YEAR})\b(?!-| season\b| {_COMPETITION.pattern})"
)


def has_calendar_dates(text: str) -> bool:
    """Dates can narrow a season even when the season is also named."""
    return bool(_DATE.search(text) or _SHORT_DATE.search(text))


def _date_words(text):
    """Read a calendar day before a numeral can become a limit or a stat."""
    text = _MONTH_THEN_DAY.sub(r"\1 \2", text)
    text = _DAY_THEN_MONTH.sub(r"\1\3 \2", text)

    # Only treat a two-part fraction as a day in date language. A shot
    # line or a 50/40/90 season must not supply a calendar constraint.
    def short_date(match):
        # Follow-ups reach this point before shot aliases have been folded.
        tail = text[match.end() :].lstrip()
        if tail and _SHOT_LINE.match(canonicalize(tail)):
            raise Clarification(
                "For a shooting line, specify the makes and attempts separately. "
                "For a date, include the year."
            )
        month, day = int(match[2]), int(match[3])
        if not 1 <= month <= 12 or not 1 <= day <= 31:
            raise Clarification("Check the calendar month and day.")
        return f"{match[1]}{month_name[month].lower()} {day}"

    text = _SHORT_DATE.sub(short_date, text)
    # A year that names a competition bounds the sample, even after an
    # open-ended date such as "after May 3 in 2018 playoffs".
    return _DAY_IN_YEAR.sub(r"\1 \2", text)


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
            notes.append(
                Note("season_label", f"{first} refers to the {int_to_season(start)} season.")
            )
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
            notes.append(
                Note("career", f"Career and all-time coverage begins in {EARLIEST_SEASON}.")
            )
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
    # A default season can anchor a whole month, never a particular day.
    # Two unanchored endpoints do not establish a year for each other.
    if (
        not span
        and any(_MONTH_DAY.fullmatch(t) for t in tokens)
        and not any(re.search(_YEAR, t) for t in tokens)
    ):
        raise Clarification("Which year or season should I use for that date?")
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


def extract_calendar(
    text: str, notes: list[str], game_ids: list[str], *, historical=False, scoreboard=False
):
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
        notes.append(Note("default_regular", "Regular season by default."))
    latest = current
    playoffs = competition == "Playoffs"
    if playoffs and (now.year == current or now.month < 4):
        latest -= 1
    if re.search(r"\ball time\b", text) and re.search(rf"\bsince {_SEASON}\b", text):
        text = re.sub(r"\ball time\b", "", text)
        notes.append("The explicit start season bounds the history.")
    text = _COMPETITION.sub(" ", _date_words(text))
    tokens = []

    def remember(match):
        tokens.append(match[0].replace("christmas day", "december 25"))
        return f"day@{len(tokens)}"

    text = re.sub(rf"\b({_YEAR}) christmas(?: day)?\b", r"christmas day \1", text)
    text = re.sub(
        r"\b(?:on|before|for|from|through|since|after) christmas\b(?! day\b)"
        r"|^christmas(?= (?:scores?|games?|scoreboard)\b)",
        r"\g<0> day",
        text,
    )
    # A year naming a holiday is a calendar year. A season spelled as
    # two years (or explicitly called a season) keeps its usual meaning.
    text = re.sub(
        rf"\bchristmas day( (?:scores?|games?|scoreboard))? (?:in |of |for )?"
        rf"({_YEAR})\b(?!-| (?:regular season|season|playoffs?)\b)",
        r"christmas day \2\1",
        text,
    )
    holiday = re.search(rf"\bchristmas day\b(?! {_YEAR}(?!-))", text)
    text = _DATE.sub(remember, text)
    if scoreboard and len(tokens) == 1:
        # Scores from one date are that day's finals. Keep actual ranges intact.
        text = re.sub(r"\bfrom (?=day@)", "on ", text)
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
    if game_ids:
        # NBA game IDs encode the competition and two-digit season start.
        years = [int(gid[3:5]) for gid in game_ids]
        years = [y + (1900 if y >= 96 else 2000) for y in years]
        if not span and any(_MONTH_DAY.fullmatch(t) for t in tokens):
            span = min(years), max(years)
    if holiday and len(tokens) == 1 and (not span or span[0] != span[1]):
        raise Clarification("Which year or season should I use for Christmas Day?")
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
            if inferred[0] != latest:
                notes.append(
                    f"From {first.isoformat()} through available games in {int_to_season(latest)}."
                )
        if span and (inferred[0] < span[0] or inferred[1] > span[1]):
            raise Clarification("Choose calendar dates within the requested season range.")
        span = span or inferred
    if game_ids:
        if span and (min(years) < span[0] or max(years) > span[1]):
            raise Clarification("Check the season or game IDs.")
        span = span or (min(years), max(years))
    if not span and historical:
        notes.append(Note("history", f"Using available history from {EARLIEST_SEASON}."))
        span = int(EARLIEST_SEASON[:4]), latest
    if not span:
        notes.append(Note("default_season", f"Default season: {int_to_season(latest)}."))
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


def date_edit(words, previous, notes, *, window):
    """Resolve an isolated day within the one season of a previous request."""
    words = _date_words(words)
    match = re.fullmatch(rf"(?:(?:{_DATE_LINK}) )?(.+)", words)
    if not match:
        return None
    day = match[1]
    if day not in {"christmas", "christmas day"} and not _MONTH_DAY.fullmatch(day):
        return None
    if previous.end_season or previous.game_ids:
        raise Clarification("Which year or season should I use for that date?")
    if window:
        raise Clarification("Apply this date before or after selecting recent games?")
    if day == "christmas":
        words += " day"
    _, resolved = extract_calendar(
        f"{words} {previous.season} {previous.season_type.lower()}", [], []
    )
    start = resolved["start_date"] or previous.start_date
    end = resolved["end_date"] or previous.end_date
    if (
        (previous.start_date and start < previous.start_date)
        or (previous.end_date and end > previous.end_date)
        or (start and end and start > end)
    ):
        raise Clarification("Should the new date replace the previous date range?")
    notes.append(f"Using the previous sample's {previous.season} season for this date.")
    return dict(start_date=start, end_date=end)
