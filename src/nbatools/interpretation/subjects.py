"""Assign people and franchises to the subject, teammate or opposing side."""

import re
from dataclasses import dataclass, field
from functools import partial

from nbatools.data.identity.aliases import TEAM_ALIASES
from nbatools.data.identity.entity_resolution import (
    canonical_player_names_by_id,
    player_ids_for_name,
    resolve_player,
    resolve_team,
)
from nbatools.data.identity.franchise import franchise_team_id
from nbatools.data.identity.teammates import participant_sides, player_team_sides, resolve_teammate
from nbatools.interpretation.language import GAME_DATES, Clarification, Resolver, player_id
from nbatools.interpretation.logic import bind_owners, player_predicate
from nbatools.interpretation.measures import ALIASES, METRICS, STAT
from nbatools.notes import Note

_HISTORICAL = {
    "SEA": ("OKC", 1996, 2007),
    "NJN": ("BKN", 1996, 2011),
    "VAN": ("MEM", 1996, 2000),
    "NOH": ("NOP", 2002, 2012),
    "CHH": ("CHA", 1996, 2001),
    "NOK": ("NOP", 2005, 2006),
    "bobcats": ("CHA", 2004, 2013),
}
_NAMES = {
    "vancouver grizzlies": "VAN",
    "new orleans hornets": "NOH",
    "new orleans/oklahoma city hornets": "NOK",
    "charlotte bobcats": "bobcats",
    **{code.lower(): code for code in _HISTORICAL},
}
_ON_BOX = rf"(?:{STAT}|stats|have|had|has)(?: per game)?"
_CLUB_LINKS = {"", "the", "and", "or", "and the", "or the", "&", "/"}
_CLUB = "|".join(map(re.escape, sorted(set(TEAM_ALIASES) | set(_NAMES), key=len, reverse=True)))
_TEAM = re.compile(
    rf"(?<!\w)(?P<vs>(?:against|vs|versus|facing) (?:the )?)?(?P<name>{_CLUB})(?!\w)"
)
_ROSTER = re.compile(
    r"^(?P<intro>(?:(?:list|show) (?:all )?)?(?:(?:how many|which|what) )?)"
    rf"(?:of )?(?:the )?(?:(?P<club>{_CLUB}) )?"
    r"(?P<players>(?:(?:non )?rookie )?(?:players?|guards?|forwards?|cent(?:er|re)s?)|"
    r"(?:non )?rookies?|who)"
    rf"(?: (?:on|for|from|with) (?:the )?(?P<member>{_CLUB}))? "
)
_RANK_CLUB = re.compile(
    rf"\b((?:top|best|biggest|worst|bottom|largest)(?: \d+)?) (?:the )?({_CLUB}) "
    r"(?=(?:(?:playoff|postseason|regular season|road|home|away|neutral) )*"
    r"(?:wins?|loss(?:es)?|victor(?:y|ies)|defeats?)\b)"
)
_CLUB_ACTION = re.compile(r" (?:(had|has|have|made|recorded|allowed) )?(?:an? )?(?=!|\()")
_CONDITIONAL = re.compile(r"\b(?:when|where|while|and|or) (?:the )?$")
# Attributes directly before a name describe that person, even when they
# follow another actor's condition ("... and rookie guard ...").
_PERSONAL = r"(?:!\d+|@a\d+\b(?! (?:@a\d+ )*@\d+))"
_PERSON = re.compile(
    r"(?<!\S)(?:(without|with|alongside|while|when|in|where|vs|against|versus) )?"
    r"(?:(?:the |an? )?(opponent|opposing|teammate) )?(both )?"
    r"((?:@a\d+ )*)(@\d+(?: and @\d+)*)"
    r"(?: (both|each))?"
    r"(?: (not playing|did not play|dnp|out|miss(?:ing|ed)?|sitting|sits|sat|"
    r"rest|rested|rests|played|plays|playing|play|have|had|has|recorded|was|is|@appearance))?"
    rf"(?: (?:a |an )?({_PERSONAL}(?: (?:(?:and|or) (?:he )?)?(?:(?:had|has|have|with|was|is) )?"
    rf"{_PERSONAL})*))?(?: (each))?"
    r"(?: (as (?:an? )?(?:teammate|opponent)|on his team|while rostered|"
    r"(?:against|vs|versus) (?:them|him)))?(?!\S)"
)
# Whole names are protected before metric aliases are canonicalized. Treat
# single-word aliases as grammar here too, so an all-player board doesn't
# need to load the player directory to look for names like "points in".
_RESERVED = set(
    (
        "at in to on by of his their he the an a and or not without for with both each where "
        "when alongside against while vs versus opponent opposing teammate which what who please "
        "show tell me rank ranked sort by find list leader leaders leaderboard record total sum "
        "led leads ratio "
        "average averaged averages averaging count had did have does has how many get was is are "
        "do they game games play played playing plays out dnp missing missed miss sits sitting sat "
        "highest lowest most fewest best worst ascending descending top bottom win wins won loss "
        "lost losses victories defeats team teams players player season log stats statistics "
        "home away road neutral score scored league nba time times qualifying matching such "
        "compare comparison over under at least more less than exactly on as injured minimum "
        "first last high low highs lows career combined allowed conceded leader leading "
        "left right head clutch bench reserve starter starters rest rested rests"
    ).split()
).union(METRICS, ALIASES)


@dataclass
class Subjects:
    team: bool = False
    roster_rank: bool = False
    players: list[int] = field(default_factory=list)
    teams: list[str] = field(default_factory=list)
    opponents: list[str] = field(default_factory=list)
    overall: bool = False
    split_by_player: int | None = None

    @property
    def subject(self):
        return "team" if self.team else "player"

    def fields(self):
        return dict(
            subject=self.subject,
            split_by_player=self.split_by_player,
            player_ids=self.players or None,
            team_ids=[franchise_team_id(name) for name in self.teams] or None,
            opponent_ids=[franchise_team_id(name) for name in self.opponents] or None,
        )


_FRANCHISE_NAMES = {
    franchise_team_id(code): name
    for name, code in sorted(TEAM_ALIASES.items(), key=lambda item: len(item[0]))
    if franchise_team_id(code)
}


def full_names(text: str, resolver: Resolver):
    """Protect whole identities before a city, month or another token takes part of one."""
    words = text.split()
    i = 0
    while i < len(words):
        if words[i][0].isalpha() and words[i] not in _RESERVED:
            for end in range(min(i + 5, len(words)), i + 1, -1):
                phrase = " ".join(words[i:end])
                if resolver is player_id and not resolve_player(phrase).is_confident:
                    continue
                if pid := resolver(phrase):
                    words[i:end] = [f"@p{pid}"]
                    break
        i += 1
    return " ".join(words)


def window_subject(text: str, resolver: Resolver) -> bool:
    """Recognize only a whole identity between a preposition and a game window."""
    if re.fullmatch(r"@p\d+", text) or _TEAM.fullmatch(text.removeprefix("the ")):
        return True
    # Full names are already protected. Leave an ambiguous surname to the
    # normal season and teammate checks instead of choosing an identity here.
    if " " in text or not text.isalpha() or text in _RESERVED:
        return False
    try:
        return resolver(text) is not None
    except Clarification:
        return True


def direct_ids(text: str):
    """Recognize labelled IDs before extracting years or other numbers."""
    text = re.sub(r"\bplayer (?:id |#)([1-9][0-9]{0,8})\b", r"@p\1", text)

    def club(match):
        name = _FRANCHISE_NAMES.get(int(match[1]))
        if not name:
            raise Clarification("Choose an NBA team ID or team name.")
        return name

    text = re.sub(r"\bteam (?:id |#)([0-9]{10})\b", club, text)
    games = []

    def game(match):
        games.extend(re.findall(r"[0-9]{10}", match[1]))
        return " "

    text = re.sub(
        r"\bgames? (?:ids? |#)?(00[24][0-9]{7}(?: (?:and )?00[24][0-9]{7})*)\b", game, text
    )
    if re.search(r"\d{10}", text):
        raise Clarification("Label each game or team ID and use ten digits.")
    return " ".join(text.split()), games


def _club_mentions(text: str):
    """Require a club slot for the verb 'was' and skip numerical minimums."""
    for match in _TEAM.finditer(text):
        name = match["name"]
        before, after = text[: match.start()], text[match.end() :]
        if name == "min" and re.match(r" (?:of )?\d{1,3}\b(?!-)", after):
            continue
        if name == "was" and not (
            match["vs"]
            or re.search(r"\b(?:top|bottom)(?: \d+)? $", before)
            or re.search(
                r"\b(?:did|do|does|have|has|compare|for|from|at|in|on|and|or|to|"
                r"play(?:s|ed)?|face(?:s|d)?|meet|met|beat|over|head to head|what was) (?:the )?$",
                before,
            )
            or not before
            and re.match(
                r" (?:record|stats|games?|teams?|home|away|road|at|vs|versus|against|"
                rf"{STAT}|players?|leaders?|leading|top|bottom|points|"
                r"head to head|and|play(?:ed)?|scored?)\b",
                after,
            )
            or re.search(r"\b(?:against|vs|versus|facing) (?:the )?\w+ $", before)
        ):
            continue
        yield match


_RESULT_BOARD = re.compile(
    r"(?<!series )\b(wins?|loss(?:es)?|victor(?:y|ies)|defeats?) (totals?|leaders?|leaderboard)\b"
)


def rank_club_games(text: str) -> str:
    """Keep the ranked unit when bringing a rank next to its result phrase."""
    text = _RANK_CLUB.sub(r"\2 \1 ", text)
    if not _RESULT_BOARD.search(text) or not re.search(
        r"\b(?:top|bottom|highest|lowest|best|worst|biggest|largest|most|fewest|rank(?:ed)?)\b",
        text,
    ):
        return text

    def count(match):
        outcome = "losses" if match[1].startswith(("loss", "defeat")) else "wins"
        if outcome == "losses" and re.search(r"\b(?:best|worst)\b", text):
            raise Clarification("Rank by the most losses or the fewest losses?")
        # A club's leaders are its players. An opposing club never supplies
        # the population. Keep "playoff" next to the count to avoid creating
        # the different condition "playoff teams".
        roster = match[2].startswith("leader") and any(
            not club["vs"] for club in _club_mentions(text[: match.start()])
        )
        people = re.search(r"\b(?:players?|starters?|reserves?|bench)\b", text)
        actor = "" if roster or people else "teams "
        return f"count {actor}{outcome}"

    text = _RESULT_BOARD.sub(count, text)
    text = re.sub(r"\b(?:biggest|largest)\b", "highest", text)
    return re.sub(
        r"\b(best|highest|worst|lowest) (\d{1,3})\b",
        lambda m: ("top " if m[1] in {"best", "highest"} else "bottom ") + m[2],
        text,
    )


def roster_population(text: str) -> tuple[str, str]:
    """Keep an actor's descriptors separate from the achievement verb.

    The ordinary subject resolver still binds the club (including historical
    aliases) and the box predicates. Keep the club away from "had N" so it
    cannot become the owner of the player's stat.
    """
    text = re.sub(r"^show me ", "show ", text)
    text = re.sub(r"^(which|what) (\w+)\b", _singular_club, text)
    match = _ROSTER.match(text)
    if not match and (head := re.match(r"^(how many|which|what) (of )?(?:the )?", text)):
        # A partitive ("which of the ...") or a plural nickname can
        # identify a set of players without the noun "players".
        club = _TEAM.match(text, head.end())
        if club and not club["vs"] and (head[2] or club["name"].endswith("s")):
            return f"{head[1]} players{text[club.end() :]}", "for " + club["name"]
    if not match or (match["club"] and match["member"]):
        return text, ""
    role = re.sub(r"\b(?:players?|who)\b", "", match["players"]).strip()
    club = match["club"] or match["member"]
    if not role and not club:
        return text, ""
    filters = f"for {club} {role}".strip() if club else role
    return match["intro"] + "players " + text[match.end() :], filters


def team_meetings(text: str) -> str:
    """Only bind a pair when both club mentions and their relationship are explicit."""
    if not re.search(r"\b(?:head to head|meet(?:ings?)?|play(?:ed)?|met)\b", text):
        return text
    clubs = list(_club_mentions(text))
    if not clubs:
        if GAME_DATES.match(text):
            return re.sub(
                r"\b(and|vs|versus) (.+?) (?:play(?:ed)? each other|head to head)\b",
                r"against \2",
                text,
            )
        return re.sub(r"\bplay(?:ed)? each other\b", "head to head", text)
    if len(clubs) != 2:
        return text
    left, right = clubs
    link = text[left.end() : right.start()].strip()
    tail = text[right.end() :]
    if link in {"and", "and the", "&"} and re.match(r" each play(?:ed)?\b", tail):
        return text[: right.end()] + tail.removeprefix(" each")
    if GAME_DATES.match(text) and link in {"and", "and the", "&"}:
        event = re.match(
            r" (?:(first|last|most recently) )?(?:play(?:ed)?|meet|met)\b"
            r"(?: each other)?(?! separately)",
            tail,
        )
        if event:
            # Put the date selector before the opponent just as in
            # "when did A last play B", preserving the remaining filters.
            order = event[1] + " " if event[1] else ""
            return text[: left.end()] + " " + order + "play " + right["name"] + tail[event.end() :]
    paired = "head to head" in text
    counted = re.search(r"\bhow many (?:times|games|meetings)\b", text) and (
        re.match(r" (?:play(?:ed)?|meet|met)\b(?! (?:each other|separately))", tail)
        or "meetings" in text
    )
    if not (paired or counted) or link not in {"and", "and the", "&", "/", "", "head to head"}:
        return text
    if "each" in text.split() or "compare" in text.split():
        return text
    if counted:
        tail = re.sub(r"^ (?:meet|met)\b", "", tail)
    text = text[: left.end()] + " against " + right["name"] + tail
    text = re.sub(r"\bhead to head\b", " ", text)
    return " ".join(re.sub(r"\bmeetings?\b", "games", text).split())


def _singular_club(m):
    """Recognize a singular nickname only in a player slot, after protecting full names."""
    word = m[2]
    candidates = [word + "s"]
    if word.endswith("y"):
        candidates.append(word[:-1] + "ies")
    if word.endswith("f"):
        candidates.append(word[:-1] + "ves")
    for club in candidates:
        if len(club) > 3 and club in TEAM_ALIASES:
            return f"{m[1]} {club} player"
    return m[0]


def _clubs(text: str, scope: Subjects, season: str, notes: list[str], end_season: str | None):
    """Resolve current franchise aliases and retain unions of opponent teams."""
    year, last = int(season[:4]), int((end_season or season)[:4])
    previous = None
    target = None
    ordered = "@recent" in text
    comparison = bool(re.search(r"\b(?:compare|comparison)\b", text))
    meetings = bool(re.search(r"\b(?:meetings?|games?) between\b|\bplay(?:ed)? each other\b", text))
    pieces = []
    venue_opponent = None
    mentions = list(_club_mentions(text))
    for match in mentions:
        name = match["name"]
        before = text[previous or 0 : match.start()]
        # Punctuation and spaces are normalized before the franchise lookup.
        # Consecutive clubs in one list inherit its side until an explicit switch.
        linked = previous is not None and before.strip() in _CLUB_LINKS
        abbr = _NAMES.get(name) or resolve_team(name).resolved
        if abbr in _HISTORICAL:
            abbr, start, end = _HISTORICAL[abbr]
            if not start <= year <= last <= end:
                raise Clarification(
                    "Choose a season when this name was used or the current franchise."
                )
        elif name == "hornets":
            # Two franchises used this name, with a gap in 2013–14.
            if 2002 <= year <= last <= 2012:
                abbr = "NOP"
            elif year <= 2013 and last >= 2002:
                raise Clarification("Which franchise do you mean, Charlotte or New Orleans?")
        if abbr == "OKC" and year < 2008:
            notes.append(
                Note(
                    "franchise_era",
                    "The Thunder franchise played in Seattle through 2007–08.",
                    key="2007-08",
                )
            )
        # Interpret the connector while both the preceding clause and the
        # franchise are visible. "On" alone may instead denote membership.
        action_link = re.search(
            r"(?<!\S)(?:play(?:s|ed|ing)?|fac(?:e|es|ed|ing)|met|meet|"
            rf"(?:score|scored|(?P<box>{_ON_BOX})|!\d+) on|wins? over|"
            r"(?:loss(?:es)?|lose|lost|opp_pts) to|beat|defeated) (?:the )?$",
            before,
        )
        member = re.search(r"\b(on|for|among) (?:the )?$", before)
        location = re.search(r"\b(at|in) (?:the )?$", before)
        # In a club's wins or losses the club owns the outcome. Contrast
        # "in [city] in wins", where the city identifies the road opponent.
        if (
            location
            and location[1] == "in"
            and re.match(
                r" (?:(?:home|road|away|neutral) )?(?:wins?|losses|victories|defeats)\b",
                text[match.end() :],
            )
        ):
            location = None
        opening_venue = (
            previous is None
            and len(mentions) == 2
            and before.strip() == "in"
            and not mentions[1]["vs"]
            and re.match(r" (?:what|how many|show|did|the)\b", text[match.end() :])
        )
        if action_link and not scope.teams and action_link["box"]:
            # Membership in "most points on the Knicks" differs from the
            # opposing side of "scored on the Knicks".
            if re.search(r"\b(?:who|players?)\b.*\b(?:score|scored)\b", before):
                raise Clarification("Do you mean players scoring for this team or against it?")
            if not re.search(r"\b(?:which|what) teams?\b", before):
                # Delay "points on a team" until the scorer's identity is
                # known. A roster leaderboard has no single named scorer.
                before = before[: action_link.start()] + action_link["box"] + " @scoring "
                action_link = None
        if action_link and not match["vs"]:
            if comparison:
                raise Clarification("Compare separate samples or just games against one another?")
            target = scope.opponents
            link = action_link[0].split()[0]
            before = before[: action_link.start()]
            if link in {"beat", "defeated"}:
                before += "wins "
            elif link == "lose":
                before += "losses "
            elif re.search(r" (?:on|over|to) ", action_link[0]):
                before += link + " "
        elif (
            location
            and not match["vs"]
            and (
                scope.teams
                or opening_venue
                or location[1] == "at"
                or re.search(
                    r"(?:@p\d+|\b(?:score|scored|play|played|pts|ppg|apg|rpg|reb|ast|stats|record))\b",
                    before,
                )
            )
        ):
            if not scope.teams and location[1] == "in" and not (scope.opponents or opening_venue):
                before = before[: location.start()] + " @city "
                location = None
            venue_opponent = abbr
            target = scope.opponents
            if location:
                before = before[: location.start()] + " away "
        elif meetings and linked and target is scope.teams:
            target = scope.opponents
            before = " "
        elif comparison and match["vs"] and scope.teams and not before.strip():
            target = scope.teams
        elif ordered and scope.teams and re.search(r"\b(?:excluding|except) (?:the )?$", before):
            target = scope.opponents
            before = before.removesuffix("the ")
        elif linked and (not match["vs"] or target is scope.opponents):
            before = " "
        else:
            target = scope.opponents if match["vs"] else scope.teams
        # Keep an explicit membership link before removing the club. In
        # "highest FG% on [club]" the club bounds the ranked players.
        if (
            target is scope.teams
            and member
            and re.search(r"\b(?:best|worst|highest|lowest|most|fewest)\b", before)
            and not re.search(r"\b(?:in|for) (?:a |1 )?game\b", before)
        ):
            scope.roster_rank = True
        pieces.append(before)
        previous = match.end()
        action = _CLUB_ACTION.match(text, previous)
        owner = None
        # A scoring verb was already folded into the threshold marker. Keep
        # "when Boston scored ..." distinct from "for Boston when he scored ...".
        if action and (action[1] or _CONDITIONAL.search(before)):
            if abbr in scope.opponents:
                target = scope.opponents
            if target and abbr not in target:
                raise Clarification("Identify which team owns each scoring condition.")
            opponent = (target is scope.opponents) != (action[1] == "allowed")
            owner = "opponent" if opponent else "team"
            previous = action.end()
        if abbr not in target:
            if ordered and target is scope.opponents:
                if not target:
                    pieces.append("@opponents")
                elif not linked:
                    raise Clarification("Give one opponent list for the recent games.")
            target.append(abbr)
        if owner:
            pieces.append(owner)
    pieces.append(text[previous or 0 :])
    if meetings:
        if len(scope.teams) != 1 or len(scope.opponents) != 1:
            raise Clarification("Which two teams met?")
        pieces = [
            re.sub(
                r"\b(meetings?|games?) between\b",
                lambda m: "game" if m[1] == "game" else "games",
                piece,
            )
            for piece in pieces
        ]
        pieces = [re.sub(r"\bplay(?:ed)? each other\b", "", piece) for piece in pieces]
    if (
        len(scope.teams) > 1
        and not comparison
        and not re.search(r"\b(?:and|or|both|each|compare|comparison)\b|[&/]", text)
    ):
        raise Clarification("Compare these teams separately or use only head-to-head games?")
    if venue_opponent and len(scope.opponents) > 1:
        raise Clarification("Which opponent hosted the game? Give one road venue.")
    if set(scope.teams) & set(scope.opponents):
        raise Clarification("Name different teams on the two sides.")
    return " ".join(" ".join(pieces).split())


def opponent_id(name, request, notes):
    """Use the same season-sensitive franchise rules for a contextual edit."""
    return club_id(name, request.season, request.end_season, notes)


def club_id(name, season, end_season, notes):
    """Resolve exactly one franchise, rejecting unconsumed modifiers."""
    scope = Subjects()
    remaining = _clubs("against " + name, scope, season, notes, end_season)
    if remaining or scope.teams or len(scope.opponents) != 1:
        raise Clarification("Name a single NBA team.")
    return franchise_team_id(scope.opponents[0])


def _same_side(fragment: str, scope: Subjects, season: str, competition: str):
    """Use the retained team identity resolver, never a player's statistics."""
    if not season or " " in fragment:
        return {}
    player = (
        canonical_player_names_by_id().get(str(scope.players[0]))
        if len(scope.players) == 1
        else None
    )
    options = {}
    for side, teams in [
        ("team", scope.teams or ([None] if player else [])),
        ("opponent", scope.opponents),
    ]:
        for team in teams:
            canonical = resolve_teammate(
                fragment,
                team=team,
                player=player if not team else None,
                season=season,
                start_season=None,
                end_season=None,
                season_type=competition,
            )
            if canonical:
                for pid in player_ids_for_name(canonical):
                    options.setdefault(int(pid), set()).add(side)
    return options


def _mentions(text: str, resolve: Resolver, scope: Subjects, season: str, competition: str):
    """Replace only confirmed whole names. Return unrecognized words unchanged."""
    words = text.split()
    names = []
    output = []
    i = 0
    lookup = partial(player_id, season=season) if resolve is player_id else resolve
    while i < len(words):
        if words[i].startswith("@p") and words[i][2:].isnumeric():
            pid = int(words[i][2:])
            output.append(f"@{len(names)}")
            names.append((pid, words[i]))
            if not scope.teams and len(names) == 1:
                scope.players.append(pid)
            i += 1
            continue
        if words[i] in _RESERVED or not words[i][0].isalpha():
            output.append(words[i])
            i += 1
            continue
        for end in range(min(i + 5, len(words)), i, -1):
            phrase = " ".join(words[i:end])
            try:
                pid = lookup(phrase)
            except Clarification:
                if resolve is not player_id:
                    raise
                sides = _same_side(phrase, scope, season, competition)
                if len(sides) != 1:
                    raise
                pid = next(iter(sides))
            if pid:
                output.append(f"@{len(names)}")
                names.append((pid, phrase))
                if not scope.teams and not scope.players and len(names) == 1:
                    scope.players.append(pid)
                i = end
                break
        else:
            output.append(words[i])
            i += 1
    scope.players.clear()
    return " ".join(output), names


# Test this after resolving names. "Top [club] games by rebounds" ranks
# games. "Top [club] by rebounds in road games" ranks the club's players.
RANKED_GAMES = re.compile(
    rf"\b(?:top|bottom|best|worst) (?:(?:[!@]\w+|home|away|road|neutral) )*(?:{STAT} )?games?\b|"
    rf"\b(?:highest|lowest) {STAT} games\b"
)


def _roster_rank(text: str, scope: Subjects, team_scope: bool) -> bool:
    """A single club can supply the pool for an individual leaderboard."""
    if len(scope.teams) != 1 or team_scope:
        return False
    if re.search(rf"\bteam (?:{STAT} )?leaders?\b", text):
        return True
    if re.search(r"\b(?:teams?|record|win_pct|(?:final_)?(?:abs_)?margin)\b", text):
        return False
    if re.search(r"\b(?:players?|leaders?|leaderboard|leading|leads|led)\b", text):
        return True
    if RANKED_GAMES.search(text) or re.search(r"\b(?:league|rank(?:ed|ing)?)\b", text):
        return False
    # A membership link recognized during club resolution remains sufficient
    # once explicit team measures, league positions and game lists are ruled out.
    return scope.roster_rank or bool(
        re.search(r"\b(?:top|bottom)\b", text)
        or re.search(r"\b(?:who|which)\b.*\b(?:best|worst|highest|lowest|most|fewest)\b", text)
    )


def subjects(
    text,
    conditions,
    season,
    competition,
    notes,
    resolver,
    *,
    end_season=None,
    context,
    team_scope=False,
    lineup=False,
):
    """Keep references and predicate markers in place until their owners are established."""
    scope = Subjects()
    text = re.sub(r"\b(which|what|by a) (\w+)\b", _singular_club, text)
    text = _clubs(text, scope, season, notes, end_season)
    text = bind_owners(text, conditions)
    # The first year of a range cannot disambiguate a shared surname for the range.
    if end_season:
        season = None
    text, names = _mentions(text, resolver, scope, season, competition)
    if (
        len(names) == 2
        and not scope.teams
        and re.search(r"\b(?:list games|how many games)\b", text)
    ):
        text = re.sub(r"@0 (?:play|meet|face) @1\b", "@0 against @1", text)
    if "@city" in text:
        sides = (
            player_team_sides(names[0][0], scope.opponents[0], season, competition)
            if season and len(names) == 1 and len(scope.opponents) == 1 and resolver is player_id
            else set()
        )
        if sides != {"opponent"}:
            raise Clarification("Do you mean games for this team or road games against it?")
        text = text.replace("@city", "away")
        notes.append("Using road games against the named team.")
    if "@scoring" in text:
        marker = ""
        if names and re.search(
            rf"@\d+ .*?\b{_ON_BOX} @scoring|"
            r"@scoring (?:by |did |does |has )?@\d+\b",
            text,
        ):
            if len(names) != 1 or len(scope.teams) != 1 or end_season:
                raise Clarification("Do you mean games for this team or against it?")
            club = scope.teams[0]
            sides = (
                player_team_sides(names[0][0], club, season, competition)
                if resolver is player_id
                else set()
            )
            if len(sides) > 1:
                raise Clarification("This player played for and against that team. Which side?")
            if not sides and resolver is player_id:
                raise Clarification("Do you mean games for this team or against it?")
            if "team" not in sides:
                if scope.opponents:
                    raise Clarification("Which team should be the opponent?")
                scope.opponents.append(scope.teams.pop())
                marker = "@opponents" if "@recent" in text else ""
                notes.append("Against the named team.")
            else:
                notes.append("As a member of the named team.")
        text = " ".join(text.replace("@scoring", marker).split())
    if len(names) == 1 and scope.teams:
        text = re.sub(
            r"\bwith @0 (?:compared (?:to|with)|vs|versus|and) without (?:him|them)\b",
            "with and without @0",
            text,
        )
    if len(names) == 2 and not scope.teams and re.search(r"\bhow many (?:games|times)\b", text):
        text = re.sub(r"@0 and @1 play(?:ed)? together\b", "@0 with @1", text)
    if len(names) == 2 and names[0][0] == names[1][0]:
        text = re.sub(
            r"\bwith @0 (?:vs|versus|and|compared (?:to|with)) without @1\b",
            "with and without @0",
            text,
        )
    text = re.sub(r"(@\d+) (?:is|was) out\b", r"\1 out", text)
    text = re.sub(r"(@\d+) also (?=sat|sits|played|plays|did not play)", r"\1 ", text)
    if len(names) == 2:
        # The pronoun refers to the only second participant. Repeated
        # names and other subjects still need independent role resolution.
        text = re.sub(
            r"\bwith @1 (?:compared (?:to|with)|vs|versus|and) without (?:him|them)\b",
            "with and without @1",
            text,
        )
        text = re.sub(r"^how much (?:did|does) (.+?) change (?=with and without )", r"\1 ", text)
    if len(names) >= 2 and (
        re.search(r"\b(?:compare|comparison|stats|statistics)\b", text)
        or re.search(r"@\d+(?: @\d+)+ and @\d+", text)
    ):
        # Only combine adjacent, resolved mentions that are part of a list.
        text = re.sub(r"(@\d+) (?=@\d+)", r"\1 and ", text)
    if (
        not lineup
        and not scope.teams
        and len(names) >= 2
        and "head to head" not in text
        and (
            pair := re.match(
                rf"^(?:compare )?((?:(?:(?:average|total) )?{STAT}(?: for)? )?)"
                r"(@0(?: (?:vs|versus) @\d+)+)(?= |$)",
                text,
            )
        )
        and (
            pair[0].startswith("compare ")
            or not text[pair.end() :].startswith((" playing", " as ", " played"))
        )
    ):
        # A leading pair followed by measures asks for separate samples.
        # "A PPG vs B" and "A against B" still require B as an opponent.
        mentions = re.findall(r"@\d+", pair[0])
        if len({names[int(m[1:])][0] for m in mentions}) != len(mentions):
            raise Clarification("Choose different players for the comparison.")
        if "record" in text.split() and not pair[0].startswith("compare "):
            if len(mentions) != 2:
                raise Clarification("Which two opponents should define the head-to-head record?")
            text = f"{mentions[0]} against {mentions[1]} {pair[1]}{text[pair.end() :]}".strip()
            text = " ".join(text.split())
            notes.append("Head-to-head record in games both played on opposing sides.")
        else:
            text = "compare " + " and ".join(mentions) + " " + pair[1] + text[pair.end() :]
            text = " ".join(text.split())
            notes.append(
                Note(
                    "separate_samples",
                    "Separate player appearances. Add head to head for opposing games.",
                )
            )
    elif len(re.findall(r"\b(?:vs|versus) @\d+", text)) > 1:
        raise Clarification("Compare each player's stats or require specific opposing players?")
    if lineup:
        scope.team = True
        scope.players = [pid for pid, _ in names]
        text = re.sub(
            r"(?:(?:featuring|including|containing|with) (?:both )?)?@\d+(?: and @\d+)*",
            " ",
            text,
        )
        return text, scope
    # Only attributes outside named mentions select a population of players.
    if "@a" in text and "@a" in _PERSON.sub("", text):
        context.players = True
    # A club can delimit a pool of players without becoming the ranked subject.
    asks_who = "who" in text.split() or ("which" in text.split() and len(scope.teams) == 1)
    scope.roster_rank = _roster_rank(text, scope, team_scope)
    explicit_players = (
        scope.roster_rank
        or context.players
        or bool(re.search(r"\bplayers?\b", text))
        or (asks_who and not team_scope and not re.search(r"\b(?:teams?|record|win_pct)\b", text))
    )
    scope.team = not explicit_players and bool(
        team_scope or scope.teams or re.search(r"\b(?:record|win_pct|teams?)\b", text)
    )

    def appearance_note():
        notes.append(
            "In the lineup means an appearance in the game. "
            "Starting and shared court time are not required."
        )

    def presence_split(match):
        if scope.split_by_player or match[2]:
            raise Clarification("Choose a single player for the with/without split.")
        scope.split_by_player = names[int(match[1])][0]
        if "@appearance" in match[0]:
            appearance_note()
        return " "

    text = re.sub(
        r"\bwith(?: (?:and|vs|versus) | */ *)without @(\d+)"
        r"(?: (?:playing|as a teammate|@appearance))?"
        r"( and @\d+)?",
        presence_split,
        text,
    )
    if re.search(r"\bhead to head\b", text):
        # A count of meetings has one orientation. A comparison needs
        # the opposing appearance filter on both subjects instead.
        if (
            len(names) == 2
            and not scope.teams
            and re.search(r"\bhow many (?:games|times)\b", text)
            and re.search(r"@0 (?:and|against|vs|versus) @1\b", text)
        ):
            text = re.sub(r"@0 (?:and|against|vs|versus) @1\b", "@0 against @1", text)
            text = text.replace("head to head", "")
            text = " ".join(text.split())
    if re.search(r"\bhead to head\b", text):
        match = re.search(r"@0 (?:vs|versus|and|against) @1\b", text)
        if not match or len(names) != 2 or scope.teams:
            raise Clarification("Which two players should be compared as opponents?")
        # On each player's row only the other player can be on the opposing side.
        predicate = {
            "op": "or",
            "conditions": [{"player_id": pid, "side": "opponent"} for pid, _ in names],
        }
        text = text[: match.start()] + "compare @0 and @1" + text[match.end() :]
        text = text.replace("head to head", " ") + f" in !{len(conditions)}"
        conditions.append(predicate)

    def possible_sides(pid):
        if not season or resolver is not player_id:
            return set()
        if len(scope.players) > 1 or len(scope.teams) > 1 or not (scope.players or scope.teams):
            return set()
        return participant_sides(
            pid,
            season,
            competition,
            player=scope.players[0] if scope.players else None,
            team=scope.teams[0] if scope.teams else None,
            opponents=scope.opponents,
        )

    def participant(m):
        connector, role, both, prefix, group, each, action, predicate, post, as_role = m.groups()
        if action == "@appearance":
            if connector not in {"with", "without", "when", "where", "while", "alongside"} or not (
                scope.players or scope.team or scope.roster_rank
            ):
                raise Clarification("Whose games should this player's appearance qualify?")
            action = None
            appearance_note()
        if prefix or predicate:
            predicate = context.player_conditions((prefix + (predicate or "")).strip(), conditions)
        if as_role and as_role.endswith(("them", "him")):
            if not scope.teams and not scope.players:
                raise Clarification("Which team or player was the opponent?")
            role = "opponent"
        elif as_role and as_role != "while rostered":
            role = "opponent" if as_role.endswith("opponent") else "teammate"
        elif (
            not role
            and scope.roster_rank
            and action in {"miss", "missed"}
            and re.match(r" for\b", text[m.end() :])
        ):
            # "Games X missed for [club]" names the roster to check. A later
            # appearance against that club cannot change the requested side.
            role = "teammate"
        if re.match(r" or @\d+", text[m.end() :]) and not predicate:
            raise Clarification("Give a separate condition for each player.")
        if (
            connector in {"with", "when", "where", "while"}
            and not role
            and asks_who
            and not scope.roster_rank
            and (not scope.players and not scope.team)
        ):
            raise Clarification("Is the named player a teammate or opponent?")
        each = each or post
        references = [names[int(index)] for index in re.findall(r"@(\d+)", group)]
        reported_rest = action in {"rests", "rested", "rest"}
        missed = reported_rest or action in {
            "miss",
            "missed",
            "missing",
            "out",
            "sits",
            "sat",
            "sitting",
        }
        player_sample = scope.players or scope.roster_rank
        if (action in {"miss", "missed"} or reported_rest) and not player_sample:
            scope.team = True
            scope.overall = not scope.teams
        witness = (
            connector in {"without", "with", "when", "where", "alongside", "while"}
            or role
            or missed
            or (
                scope.team
                and predicate
                and (
                    connector == "in"
                    or (not connector and text[: m.start()].endswith(("and ", "or ")))
                )
            )
            or ((player_sample or scope.team) and connector in {"against", "vs", "versus"})
        )
        if not witness or (
            not (player_sample or scope.team)
            and not role
            and connector in {"with", "in", "when", "where"}
        ):
            if role or missed or action in {"not playing", "did not play", "dnp"}:
                raise Clarification("Which team or player should the condition apply to?")
            if scope.players or ("record" in text.split() and scope.teams):
                raise Clarification("State the player’s role in the matchup.")
            scope.team = False
            scope.roster_rank = False
            scope.players.extend(pid for pid, _ in references)
            return " " + (predicate or "") + " "
        if not predicate and text[m.end() :].startswith(" ( "):
            raise Clarification("Give the named player’s condition separately.")
        if as_role == "while rostered" and connector == "without":
            state = "missed"
        elif connector == "without" or action in {"not playing", "did not play", "dnp"}:
            state = "without"
        elif scope.players and action in {"sits", "sat", "sitting"} and not as_role:
            # A scorer split asks about appearances. Keep explicit roster,
            # team absence and reported-rest questions on their stricter path.
            state = "without"
        elif missed:
            state = "missed"
        else:
            state = "with"
        if predicate and len(references) > 1 and not (both or each):
            raise Clarification("Should each player meet that threshold?")
        markers = []
        default_state = state
        for pid, phrase in references:
            state = default_state
            side = "team"
            if role in {"opponent", "opposing"} or connector in {"against", "vs", "versus"}:
                side = "opponent"
            elif (
                scope.roster_rank
                and not scope.opponents
                and not role
                and connector == "with"
                and state == "with"
            ):
                # "With X playing" has the same membership link as "with X",
                # even if a trade also put X on the opposing side that season.
                notes.append("Using appearances for this club. The named player is also eligible.")
            elif not role and (scope.opponents or state != "with" or predicate or action):
                sides = possible_sides(pid)
                if not sides and scope.opponents and resolver is player_id:
                    if phrase.startswith("@p"):
                        phrase = canonical_player_names_by_id().get(str(pid), phrase)
                    sides = _same_side(phrase.split()[-1], scope, season, competition).get(
                        pid, set()
                    )
                if (
                    len(sides) > 1
                    or not sides
                    and (
                        scope.opponents
                        or (
                            resolver is player_id
                            and scope.players
                            and (
                                missed
                                or action
                                in {
                                    "not playing",
                                    "did not play",
                                    "dnp",
                                }
                            )
                        )
                    )
                ):
                    raise Clarification("Should the player be a teammate or an opponent?")
                if sides == {"opponent"}:
                    if connector == "without" and not scope.opponents:
                        raise Clarification(
                            "Do you mean a teammate's absence or games against the other "
                            "player's team when he was out?"
                        )
                    side = "opponent"
                    if state != "with":
                        state = "missed"
                        notes.append("Using verified absences on the opposing roster.")
                    else:
                        notes.append("Using the named player as an opponent in the same game.")
            step = {"player_id": pid, "side": side, "state": state}
            if reported_rest:
                step["reason"] = "reported_rest"
            if predicate:
                if state != "with":
                    raise Clarification("Whose statistic should be filtered during the absence?")
                step = player_predicate(step, predicate, conditions)
            markers.append(f"!{len(conditions)}")
            conditions.append(step)
        return " " + " and ".join(markers) + " "

    # A coordinated predicate on the participant must not drift back to
    # the subject when the appearance clause ends.
    if re.search(r"@appearance and !\d+", text):
        raise Clarification("Which player's box should meet the extra condition?")
    text = re.sub(
        r"@appearance and (?:played|had|has|recorded|scored) (?=!\d+)", "@appearance ", text
    )
    text = _PERSON.sub(participant, text)
    if "@appearance" in text:
        raise Clarification("Whose appearance in the lineup should I check?")
    if "@opponents" in text:
        # A global opponent_ids filter would always run before the last-N cut.
        text = text.replace("@opponents", f"!{len(conditions)}")
        ids = [franchise_team_id(name) for name in scope.opponents]
        conditions.append({"side": "opponent", "ids": ids})
        scope.opponents.clear()
    if scope.split_by_player and "opponent" in possible_sides(scope.split_by_player):
        raise Clarification(
            "Do you want a teammate split or appearances against the other player's team "
            "when he played versus when he was out?"
        )
    if scope.split_by_player in scope.players:
        raise Clarification("Whose results should be compared with and without that player?")
    return context.resolve_results(" ".join(text.split()), scope.team, notes), scope
