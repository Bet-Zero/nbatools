import type { ReactNode } from "react";
import type {
  QueryResponse,
  ResultMetadata,
  SectionRow,
} from "../../../api/types";
import { Badge } from "../../../design-system";
import {
  formatColHeader,
  formatProseValue,
  formatValue,
} from "../../tableFormatting";
import EntityIdentity from "../primitives/EntityIdentity";
import RawDetailToggle from "../primitives/RawDetailToggle";
import ResultHero from "../primitives/ResultHero";
import ResultTable, { type ResultTableColumn } from "../primitives/ResultTable";
import {
  resultTableSourceKeys,
  rowsHaveAdditionalDetailFields,
} from "../primitives/detailTables";
import styles from "./RecordResult.module.css";

type RecordMode =
  | "team_record"
  | "record_by_decade"
  | "record_by_decade_leaderboard"
  | "matchup_by_decade";

interface Props {
  data: QueryResponse;
  mode: RecordMode;
  afterHero?: ReactNode;
}

type TeamDisplay = {
  id: number | string | null;
  abbr: string | null;
  name: string;
};

const TEAM_RECORD_DEFAULT_STATS = [
  "games",
  "win_pct",
  "pts_avg",
  "plus_minus_avg",
];

const TEAM_RECORD_BY_SEASON_STATS = [
  "win_pct",
  "pts_avg",
  "opponent_pts_avg",
  "plus_minus_avg",
  "net_rating",
  "off_rating",
  "def_rating",
  "reb_avg",
  "ast_avg",
  "fg_pct_avg",
  "fg3_pct_avg",
  "ft_pct_avg",
  "ts_pct_avg",
  "efg_pct_avg",
  "fg3m_avg",
  "pace",
  "season_type",
];

const MULTI_PERIOD_SCOPES = new Set([
  "career",
  "season_range",
  "all_time",
  "decade",
]);

const RECORD_LABELS: Record<string, string> = {
  ast_avg: "AST",
  decade: "Decade",
  def_rating: "DRtg",
  efg_pct_avg: "eFG%",
  fg3m_avg: "3PM",
  fg3_pct_avg: "3P%",
  fg_pct_avg: "FG%",
  ft_pct_avg: "FT%",
  games: "Games",
  games_played: "Games",
  losses: "Losses",
  net_rating: "Net",
  opponent_pts_avg: "Opp PPG",
  plus_minus_avg: "+/-",
  pts_avg: "PPG",
  reb_avg: "REB",
  season_type: "Season Type",
  seasons: "Seasons",
  seasons_appeared: "Seasons",
  ts_pct_avg: "TS%",
  win_pct: "Win %",
  wins: "Wins",
};

export default function RecordResult({ data, mode, afterHero }: Props) {
  switch (mode) {
    case "team_record":
      return <TeamRecordResult data={data} afterHero={afterHero} />;
    case "record_by_decade":
      return <RecordByDecadeResult data={data} afterHero={afterHero} />;
    case "record_by_decade_leaderboard":
      return (
        <RecordByDecadeLeaderboardResult data={data} afterHero={afterHero} />
      );
    case "matchup_by_decade":
      return <MatchupByDecadeResult data={data} afterHero={afterHero} />;
  }
}

function TeamRecordResult({
  data,
  afterHero,
}: {
  data: QueryResponse;
  afterHero?: ReactNode;
}) {
  const sections = data.result?.sections ?? {};
  const summary = sections.summary ?? [];
  const bySeasonRows = sortedBySeasonRows(sections.by_season ?? []);
  const row = summary[0];
  if (!row) return null;

  const team = teamDisplay(data.result?.metadata, row);
  const opponent = opponentDisplay(data.result?.metadata);
  const showBySeason = shouldShowBySeason(data.result?.metadata, bySeasonRows);
  const summaryColumns = teamRecordColumns(
    team,
    opponent,
    summary,
    data.result?.metadata,
  );
  const bySeasonColumns = teamRecordBySeasonColumns(bySeasonRows);
  const hasSummaryDetail = rowsHaveAdditionalDetailFields(
    summary,
    resultTableSourceKeys(summaryColumns),
  );
  const hasBySeasonDetail = rowsHaveAdditionalDetailFields(
    sections.by_season ?? [],
    resultTableSourceKeys(bySeasonColumns),
  );

  return (
    <section className={styles.pattern} aria-label="Team record result">
      <ResultHero
        sentence={teamRecordSentence(team, opponent, row, data)}
        subjectIllustration={teamIdentity(team)}
        tone="team"
        teamAccentAbbr={team.abbr}
      />
      {afterHero}
      <ResultTable
        rows={summary}
        columns={summaryColumns}
        highlightColumnKey="record"
        ariaLabel="Team record"
        getRowKey={(_summaryRow, index) => `${team.name}-${index}`}
      />
      {showBySeason && (
        <ResultTable
          rows={bySeasonRows}
          columns={bySeasonColumns}
          highlightColumnKey="win_pct"
          ariaLabel="Team record by season"
          getRowKey={(seasonRow, index) =>
            `${textValue(seasonRow, "season") ?? "season"}-${index}`
          }
        />
      )}
      {hasSummaryDetail && (
        <RawDetailToggle
          title="Record Detail"
          rows={summary}
          collapsedLabel="Show additional columns"
          expandedLabel="Hide additional columns"
        />
      )}
      {hasBySeasonDetail && (
        <RawDetailToggle
          title="By Season Detail"
          rows={sections.by_season ?? []}
          collapsedLabel="Show additional columns"
          expandedLabel="Hide additional columns"
        />
      )}
    </section>
  );
}

function RecordByDecadeResult({
  data,
  afterHero,
}: {
  data: QueryResponse;
  afterHero?: ReactNode;
}) {
  const sections = data.result?.sections ?? {};
  const summary = sections.summary ?? [];
  const rows = sections.by_season ?? [];
  const row = summary[0];
  if (!row && rows.length === 0) return null;

  const team = teamDisplay(data.result?.metadata, row ?? rows[0]);

  return (
    <section className={styles.pattern} aria-label="Record by decade result">
      <ResultHero
        sentence={recordByDecadeSentence(team, row, data)}
        subjectIllustration={teamIdentity(team)}
        tone="team"
        teamAccentAbbr={team.abbr}
      />
      {afterHero}
      <ResultTable
        rows={rows}
        columns={decadeRecordColumns(rows)}
        highlightColumnKey="win_pct"
        ariaLabel="Record by decade"
        getRowKey={(decadeRow, index) =>
          `${textValue(decadeRow, "decade") ?? "decade"}-${index}`
        }
      />
      <RawDetailToggle
        title="Record Detail"
        rows={summary}
        collapsedLabel="Show record details"
        expandedLabel="Hide record details"
      />
    </section>
  );
}

function RecordByDecadeLeaderboardResult({
  data,
  afterHero,
}: {
  data: QueryResponse;
  afterHero?: ReactNode;
}) {
  const rows = data.result?.sections?.leaderboard ?? [];
  if (rows.length === 0) return null;

  const metric = recordLeaderboardMetric(rows, data);
  const first = rows[0];
  const team = teamDisplay(data.result?.metadata, first);

  return (
    <section
      className={styles.pattern}
      aria-label="Record by decade leaderboard result"
    >
      <ResultHero
        sentence={recordLeaderboardSentence(team, first, metric, data)}
        subjectIllustration={teamIdentity(team)}
        tone="team"
        teamAccentAbbr={team.abbr}
      />
      {afterHero}
      <ResultTable
        rows={rows}
        columns={recordLeaderboardColumns(rows, metric)}
        highlightColumnKey={metric}
        ariaLabel="Record by decade leaderboard"
        getRowKey={(leaderboardRow, index) =>
          `${rankValue(leaderboardRow, index)}-${teamNameFromRow(leaderboardRow)}-${
            textValue(leaderboardRow, "decade") ?? "decade"
          }`
        }
      />
    </section>
  );
}

function MatchupByDecadeResult({
  data,
  afterHero,
}: {
  data: QueryResponse;
  afterHero?: ReactNode;
}) {
  const sections = data.result?.sections ?? {};
  const summary = sections.summary ?? [];
  const comparison = sections.comparison ?? [];
  if (summary.length === 0 && comparison.length === 0) return null;

  const teams = matchupTeams(data.result?.metadata, summary, comparison[0]);

  return (
    <section className={styles.pattern} aria-label="Matchup by decade result">
      <ResultHero
        sentence={matchupByDecadeSentence(teams, summary, data)}
        subjectIllustration={<MatchupIdentity teams={teams} />}
        tone="neutral"
      />
      {afterHero}
      <ResultTable
        rows={comparison}
        columns={matchupColumns(comparison, teams)}
        ariaLabel="Matchup by decade"
        getRowKey={(row, index) =>
          `${textValue(row, "decade") ?? "decade"}-${index}`
        }
      />
      <RawDetailToggle
        title="Matchup Summary Detail"
        rows={summary}
        collapsedLabel="Show matchup summary"
        expandedLabel="Hide matchup summary"
      />
    </section>
  );
}

function teamRecordColumns(
  team: TeamDisplay,
  opponent: TeamDisplay | null,
  rows: SectionRow[],
  metadata: ResultMetadata | undefined,
): Array<ResultTableColumn<SectionRow>> {
  const opponentGroup = opponentGroupLabel(metadata);
  const location = locationFilterLabel(metadata);
  const columns: Array<ResultTableColumn<SectionRow>> = [
    {
      key: "team",
      sourceKeys: ["team", "team_name", "team_abbr", "team_id"],
      header: "Team",
      mobilePriority: "primary",
      render: () => (
        <span className={styles.entityCell}>{teamIdentity(team)}</span>
      ),
    },
  ];

  columns.push({
    key: "record",
    sourceKeys: ["wins", "losses"],
    header: "W-L",
    align: "center",
    mobilePriority: "primary",
    render: (row) => recordText(row),
  });

  for (const key of TEAM_RECORD_DEFAULT_STATS) {
    if (rows.some((row) => hasValue(row[key]))) {
      columns.push(valueColumn(key));
    }
  }

  if (opponentGroup) {
    columns.push({
      key: "opponent_group",
      sourceKeys: ["opponent_quality"],
      header: "Opponent Group",
      mobilePriority: "secondary",
      render: () => opponentGroup,
    });
  }

  if (location) {
    columns.push({
      key: "location",
      sourceKeys: ["home_only", "away_only"],
      header: "Home/Away",
      mobilePriority: "secondary",
      render: () => location,
    });
  }

  if (opponent) {
    columns.push({
      key: "opponent",
      sourceKeys: ["opponent", "opponent_team_name", "opponent_team_abbr"],
      header: "Opponent",
      mobilePriority: "secondary",
      render: () => (
        <span className={styles.entityCell}>{teamIdentity(opponent)}</span>
      ),
    });
  }

  return columns;
}

function teamRecordBySeasonColumns(
  rows: SectionRow[],
): Array<ResultTableColumn<SectionRow>> {
  const columns: Array<ResultTableColumn<SectionRow>> = [valueColumn("season")];
  const gamesColumn =
    optionalValueColumn("games", rows) ??
    optionalValueColumn("games_played", rows);
  if (gamesColumn) {
    columns.push(gamesColumn);
  }

  if (rows.some((row) => hasValue(row.wins) || hasValue(row.losses))) {
    columns.push({
      key: "record",
      sourceKeys: ["wins", "losses"],
      header: "W-L",
      align: "center",
      render: (row) => recordText(row) ?? "—",
    });
  }

  for (const key of TEAM_RECORD_BY_SEASON_STATS) {
    if (key === "games" || key === "games_played") continue;
    if (rows.some((row) => hasValue(row[key]))) {
      columns.push(valueColumn(key));
    }
  }

  return columns;
}

function decadeRecordColumns(
  rows: SectionRow[],
): Array<ResultTableColumn<SectionRow>> {
  return [
    valueColumn("decade"),
    optionalValueColumn("seasons_appeared", rows),
    {
      key: "record",
      sourceKeys: ["wins", "losses"],
      header: "W-L",
      align: "center",
      render: (row: SectionRow) => recordText(row),
    },
    valueColumn("win_pct"),
    optionalValueColumn("games", rows),
    optionalValueColumn("season_type", rows),
  ].filter((column): column is ResultTableColumn<SectionRow> =>
    Boolean(column),
  );
}

function recordLeaderboardColumns(
  rows: SectionRow[],
  metric: string,
): Array<ResultTableColumn<SectionRow>> {
  const columns: Array<ResultTableColumn<SectionRow> | null> = [
    {
      key: "rank",
      sourceKeys: ["rank"],
      header: "#",
      align: "center",
      render: rankValue,
    },
    {
      key: "team",
      sourceKeys: ["team", "team_name", "team_abbr", "team_id"],
      header: "Team",
      render: (row) => (
        <span className={styles.entityCell}>
          {teamIdentity(teamDisplay(undefined, row))}
        </span>
      ),
    },
    optionalValueColumn("decade", rows),
    valueColumn(metric),
    {
      key: "record",
      sourceKeys: ["wins", "losses"],
      header: "W-L",
      align: "center",
      render: (row) => recordText(row),
    },
    metric === "games_played"
      ? null
      : optionalValueColumn("games_played", rows),
    metric === "games" ? null : optionalValueColumn("games", rows),
    metric === "win_pct" ? null : optionalValueColumn("win_pct", rows),
    optionalValueColumn("seasons", rows),
    optionalValueColumn("season_type", rows),
  ];

  return columns.filter((column): column is ResultTableColumn<SectionRow> =>
    Boolean(column),
  );
}

function matchupColumns(
  rows: SectionRow[],
  teams: TeamDisplay[],
): Array<ResultTableColumn<SectionRow>> {
  const [first, second] = matchupPrefixes(rows, teams);
  const columns: Array<ResultTableColumn<SectionRow>> = [valueColumn("decade")];

  columns.push({
    key: "games",
    sourceKeys: [
      "games",
      `${first}_wins`,
      `${first}_losses`,
      `${second}_wins`,
      `${second}_losses`,
    ],
    header: "Games",
    numeric: true,
    render: (row) => matchupGames(row, first, second) ?? "—",
  });

  for (const prefix of [first, second]) {
    columns.push({
      key: `${prefix}_record`,
      sourceKeys: [`${prefix}_wins`, `${prefix}_losses`],
      header: `${prefix} W-L`,
      align: "center",
      render: (row) => prefixedRecordText(row, prefix),
    });
    const pctKey = `${prefix}_win_pct`;
    if (rows.some((row) => hasValue(row[pctKey]))) {
      columns.push(valueColumn(pctKey, `${prefix} Win %`));
    }
    for (const key of [`${prefix}_pts_avg`, `${prefix}_pts_per_game`]) {
      if (rows.some((row) => hasValue(row[key]))) {
        columns.push(valueColumn(key, `${prefix} PPG`));
      }
    }
  }

  return columns;
}

function shouldShowBySeason(
  metadata: ResultMetadata | undefined,
  rows: SectionRow[],
): boolean {
  return (
    rows.length > 0 &&
    typeof metadata?.scope_kind === "string" &&
    MULTI_PERIOD_SCOPES.has(metadata.scope_kind)
  );
}

function sortedBySeasonRows(rows: SectionRow[]): SectionRow[] {
  return [...rows].sort((a, b) => {
    const aSeason = textValue(a, "season") ?? textValue(a, "seasons") ?? "";
    const bSeason = textValue(b, "season") ?? textValue(b, "seasons") ?? "";
    return bSeason.localeCompare(aSeason);
  });
}

function valueColumn(
  key: string,
  labelOverride?: string,
): ResultTableColumn<SectionRow> {
  return {
    key,
    sourceKeys: [key],
    header: labelOverride ?? columnLabel(key),
    numeric: isNumericKey(key),
    align: isNumericKey(key) ? "right" : "left",
    mobilePriority: recordMobilePriority(key),
    render: (row) => formatValue(row[key], key),
  };
}

function recordMobilePriority(
  key: string,
): ResultTableColumn<SectionRow>["mobilePriority"] {
  if (
    key === "games" ||
    key === "games_played" ||
    key === "win_pct" ||
    key === "season" ||
    key === "decade"
  ) {
    return "primary";
  }
  return "secondary";
}

function optionalValueColumn(
  key: string,
  rows: SectionRow[],
): ResultTableColumn<SectionRow> | null {
  return rows.some((row) => hasValue(row[key])) ? valueColumn(key) : null;
}

function teamRecordSentence(
  team: TeamDisplay,
  opponent: TeamDisplay | null,
  row: SectionRow,
  data: QueryResponse,
): string {
  const metadata = data.result?.metadata;
  const opponentGroup = opponentGroupLabel(metadata);
  const opponentPhrase = teamRecordOpponentPhrase(
    opponent,
    opponentGroup,
    row,
    metadata,
  );
  const context = recordContext(row, metadata, data.query, {
    suppressSeason: Boolean(opponentGroup && /playoff teams/i.test(opponentGroup)),
    suppressSeasonType: Boolean(opponentGroup),
  });
  const neverPlayed = metadata?.record_never_played ?? [];
  const withoutPlayer = metadataText(metadata, "without_player")
    ?.split(" and ")
    .filter((name) => !neverPlayed.includes(name))
    .join(" and ");
  const record = recordText(row);
  const winPct = hasValue(row.win_pct)
    ? `, a ${formatProseValue(row.win_pct, "win_pct")} win rate`
    : "";

  if (record) {
    const sample = withoutPlayer || neverPlayed.length > 0 ? ` in ${gameCountPhrase(row)}` : "";
    const absence = withoutPlayer ? ` without ${withoutPlayer}` : "";
    const explanation = neverPlayed.length > 0
      ? ` ${neverPlayed.join(" and ")} didn't play for the ${team.name} in the requested season.`
      : "";
    return `The ${team.name} are ${record}${sample}${absence}${context}${opponentPhrase}${winPct}.${explanation}`;
  }
  return `The ${team.name} have a record summary${context}${opponentPhrase}.`;
}

function recordByDecadeSentence(
  team: TeamDisplay,
  row: SectionRow | undefined,
  data: QueryResponse,
): string {
  if (!row) return `The ${team.name} have decade records available.`;

  const context = recordByDecadeContext(row, data.result?.metadata);
  const record = recordText(row);
  const winPct = hasValue(row.win_pct)
    ? ` (${formatProseValue(row.win_pct, "win_pct")})`
    : "";

  if (record) {
    return `The ${team.name} are ${record}${winPct}${context}.`;
  }
  return `The ${team.name} have records${context}.`;
}

function recordLeaderboardSentence(
  team: TeamDisplay,
  row: SectionRow,
  metric: string,
  data: QueryResponse,
): string {
  const decade = textValue(row, "decade");
  const decadeContext = decade ? ` in the ${decade}` : "";
  const since = sinceContext(data.query);
  const metricValue = formatProseValue(row[metric], metric);

  if (metric === "wins") {
    return `The ${team.name} won the most games${decadeContext}${since}, with ${metricValue} wins.`;
  }
  if (metric === "losses") {
    return `The ${team.name} had the most losses${decadeContext}${since}, with ${metricValue} losses.`;
  }
  if (metric === "win_pct") {
    return `The ${team.name} had the best winning percentage${decadeContext}${since}, at ${metricValue}.`;
  }
  if (metric === "games_played" || metric === "games") {
    return `The ${team.name} played the most games${decadeContext}${since}, with ${metricValue}.`;
  }
  return `The ${team.name} led the historical leaderboard${decadeContext}${since}, with ${metricValue} ${columnLabel(
    metric,
  ).toLowerCase()}.`;
}

function matchupByDecadeSentence(
  teams: TeamDisplay[],
  summary: SectionRow[],
  data: QueryResponse,
): string {
  const [first, second] = teams;
  const firstName = first?.name ?? "Team 1";
  const secondName = second?.name ?? "Team 2";
  const firstRow = summary[0];
  const record = firstRow ? recordText(firstRow) : null;
  const wins = firstRow ? numericValue(firstRow, "wins") : null;
  const losses = firstRow ? numericValue(firstRow, "losses") : null;
  const context = matchupContext(data.result?.metadata, data);

  if (record && wins !== null && losses !== null) {
    if (wins > losses) {
      return `The ${firstName} lead the ${secondName} ${record}${context}.`;
    }
    if (wins < losses) {
      return `The ${secondName} lead the ${firstName} ${losses}-${wins}${context}.`;
    }
    return `The ${firstName} and ${secondName} are tied ${record}${context}.`;
  }

  return `The ${firstName} and ${secondName} have matchup records${context}.`;
}

function recordLeaderboardMetric(
  rows: SectionRow[],
  data: QueryResponse,
): string {
  const metadata = data.result?.metadata;
  const stat =
    metadataText(metadata, "stat") ?? metadataText(metadata, "metric");
  if (stat && rows.some((row) => hasValue(row[stat]))) return stat;

  const query =
    `${data.query ?? ""} ${metadata?.query_text ?? ""}`.toLowerCase();
  if (
    /\b(losses|worst)\b/.test(query) &&
    rows.some((row) => hasValue(row.losses))
  ) {
    return "losses";
  }
  if (
    /\b(winningest|most wins|wins)\b/.test(query) &&
    rows.some((row) => hasValue(row.wins))
  ) {
    return "wins";
  }
  if (
    /\b(win pct|winning percentage|winning pct|best record)\b/.test(query) &&
    rows.some((row) => hasValue(row.win_pct))
  ) {
    return "win_pct";
  }
  if (/\b(games played|most games)\b/.test(query)) {
    if (rows.some((row) => hasValue(row.games_played))) return "games_played";
    if (rows.some((row) => hasValue(row.games))) return "games";
  }
  if (rows.some((row) => hasValue(row.wins))) return "wins";
  if (rows.some((row) => hasValue(row.win_pct))) return "win_pct";
  return (
    Object.keys(rows[0] ?? {}).find((key) =>
      rows.some((row) => hasValue(row[key])),
    ) ?? "rank"
  );
}

function recordContext(
  row: SectionRow,
  metadata: ResultMetadata | undefined,
  query: string,
  options: { suppressSeason?: boolean; suppressSeasonType?: boolean } = {},
): string {
  if (!options.suppressSeason && /\bthis season\b/i.test(query)) {
    return " this season";
  }

  const season = metadataText(metadata, "season");
  const seasonType = options.suppressSeasonType
    ? null
    : textValue(row, "season_type") ?? metadataText(metadata, "season_type");
  if (season && !options.suppressSeason) {
    return ` in the ${season}${seasonType ? ` ${seasonType.toLowerCase()}` : ""}`;
  }

  return recordRangeContext(row, metadata, options);
}

function recordRangeContext(
  row: SectionRow,
  metadata: ResultMetadata | undefined,
  options: { suppressSeason?: boolean; suppressSeasonType?: boolean } = {},
): string {
  const start =
    textValue(row, "season_start") ?? metadataText(metadata, "start_season");
  const end =
    textValue(row, "season_end") ?? metadataText(metadata, "end_season");
  const seasonType = options.suppressSeasonType
    ? null
    : textValue(row, "season_type") ?? metadataText(metadata, "season_type");
  const singleSeasonSuffix = seasonType ? ` ${seasonType.toLowerCase()}` : "";
  const rangeSuffix = seasonType ? ` in the ${seasonType.toLowerCase()}` : "";

  if (options.suppressSeason) {
    return seasonType ? ` in the ${seasonType.toLowerCase()}` : "";
  }
  if (start && end) {
    return start === end
      ? ` in the ${start}${singleSeasonSuffix}`
      : ` from ${start} to ${end}${rangeSuffix}`;
  }
  if (start) return ` since ${start}${rangeSuffix}`;
  if (end) return ` through ${end}${rangeSuffix}`;
  return seasonType ? ` in the ${seasonType.toLowerCase()}` : "";
}

function recordByDecadeContext(
  row: SectionRow,
  metadata: ResultMetadata | undefined,
): string {
  const start =
    textValue(row, "season_start") ?? metadataText(metadata, "start_season");
  const end =
    textValue(row, "season_end") ?? metadataText(metadata, "end_season");
  const seasonType =
    textValue(row, "season_type") ?? metadataText(metadata, "season_type");
  const typePrefix = seasonType ? ` in the ${seasonType.toLowerCase()}` : "";

  if (start && end) {
    return start === end
      ? `${typePrefix} in ${start}`
      : `${typePrefix} from ${start} to ${end}`;
  }
  if (start) return `${typePrefix} since ${start}`;
  if (end) return `${typePrefix} through ${end}`;
  return typePrefix;
}

function matchupContext(
  metadata: ResultMetadata | undefined,
  data: QueryResponse,
): string {
  const seasonType = metadataText(metadata, "season_type");
  const gameType = seasonType
    ? ` in ${seasonType.toLowerCase().replace("regular season", "regular-season")} games`
    : "";
  const range = rangeFromMetadataOrNotices(metadata, data);
  return `${gameType}${range ? ` from ${range.start} through ${range.end}` : ""}`;
}

function sinceContext(query: string): string {
  const match = query.match(/\bsince\s+(\d{4})\b/i);
  return match ? ` since ${match[1]}` : "";
}

function MatchupIdentity({ teams }: { teams: TeamDisplay[] }) {
  if (teams.length === 0) return null;

  return (
    <span className={styles.matchupIdentity}>
      {teams[0] && teamIdentity(teams[0])}
      {teams[1] && (
        <Badge variant="neutral" size="sm" uppercase>
          vs
        </Badge>
      )}
      {teams[1] && teamIdentity(teams[1])}
    </span>
  );
}

function teamIdentity(team: TeamDisplay): ReactNode {
  return (
    <EntityIdentity
      kind="team"
      teamId={team.id}
      teamAbbr={team.abbr}
      teamName={team.name}
    />
  );
}

function teamDisplay(
  metadata: ResultMetadata | undefined,
  row: SectionRow | undefined,
): TeamDisplay {
  const context = metadata?.team_context;
  return {
    id: identityId(row?.team_id) ?? context?.team_id ?? null,
    abbr:
      textValue(row, "team_abbr") ??
      context?.team_abbr ??
      textValue(row, "team") ??
      null,
    name:
      textValue(row, "team_name") ??
      context?.team_name ??
      textValue(row, "team") ??
      textValue(row, "team_abbr") ??
      "Team",
  };
}

function opponentDisplay(
  metadata: ResultMetadata | undefined,
): TeamDisplay | null {
  const context = metadata?.opponent_context;
  if (!context) return null;
  return {
    id: context.team_id,
    abbr: context.team_abbr,
    name: context.team_name ?? context.team_abbr ?? "opponent",
  };
}

function teamRecordOpponentPhrase(
  opponent: TeamDisplay | null,
  opponentGroup: string | null,
  row: SectionRow,
  metadata: ResultMetadata | undefined,
): string {
  if (metadata?.opponents?.length) {
    return ` against ${metadata.opponents.join(" or ")}`;
  }
  if (opponentGroup) {
    const season = teamRecordSeasonLabel(row, metadata);
    if (/^playoff teams$/i.test(opponentGroup) && season) {
      return ` against ${season} playoff teams`;
    }
    return ` against ${opponentGroup.toLowerCase()}`;
  }
  return opponent ? ` against ${opponent.name === opponent.abbr ? "" : "the "}${opponent.name}` : "";
}

function opponentGroupLabel(metadata: ResultMetadata | undefined): string | null {
  const quality = appliedFilterValue(metadata, "Opponent quality");
  if (!quality) return null;
  return quality
    .replace(/\bplayoff teams\b/i, "Playoff Teams")
    .replace(/\bgood teams\b/i, "Good Teams")
    .replace(/\btop teams\b/i, "Top Teams")
    .replace(/\bcontenders\b/i, "Contenders")
    .replace(/\bteams over \.500\b/i, "Winning Teams")
    .replace(/\bwinning teams\b/i, "Winning Teams")
    .replace(/\btop-10 defenses\b/i, "Top-10 Defenses");
}

function teamRecordSeasonLabel(
  row: SectionRow | undefined,
  metadata: ResultMetadata | undefined,
): string | null {
  const direct = textValue(row, "season") ?? metadataText(metadata, "season");
  if (direct) return direct;
  const start =
    textValue(row, "season_start") ?? metadataText(metadata, "start_season");
  const end =
    textValue(row, "season_end") ?? metadataText(metadata, "end_season");
  if (start && end) return start === end ? start : `${start} to ${end}`;
  return start ?? end;
}

function locationFilterLabel(metadata: ResultMetadata | undefined): string | null {
  return appliedFilterValue(metadata, "Location");
}

function appliedFilterValue(
  metadata: ResultMetadata | undefined,
  label: string,
): string | null {
  const filters = metadata?.applied_filters;
  if (!Array.isArray(filters)) return null;
  const match = filters.find(
    (filter) => filter.label.toLowerCase() === label.toLowerCase(),
  );
  return match?.value ?? null;
}

function matchupTeams(
  metadata: ResultMetadata | undefined,
  summary: SectionRow[],
  comparisonRow: SectionRow | undefined,
): TeamDisplay[] {
  const contexts = metadata?.teams_context ?? [];
  const prefixes = matchupPrefixes(comparisonRow ? [comparisonRow] : [], []);
  return [0, 1].map((index) => {
    const context = contexts[index];
    const row = summary[index];
    return {
      id: identityId(row?.team_id) ?? context?.team_id ?? null,
      abbr:
        textValue(row, "team_abbr") ??
        context?.team_abbr ??
        prefixes[index] ??
        null,
      name:
        textValue(row, "team_name") ??
        context?.team_name ??
        textValue(row, "team") ??
        prefixes[index] ??
        `Team ${index + 1}`,
    };
  });
}

function matchupPrefixes(
  rows: SectionRow[],
  teams: TeamDisplay[],
): [string, string] {
  const fromTeams = teams
    .map((team) => team.abbr)
    .filter((abbr): abbr is string => Boolean(abbr));
  if (fromTeams.length >= 2) return [fromTeams[0], fromTeams[1]];

  const prefixes = rows
    .flatMap((row) => Object.keys(row))
    .map((key) => key.match(/^(.+)_wins$/)?.[1])
    .filter((prefix): prefix is string => Boolean(prefix));

  return [
    prefixes[0] ?? fromTeams[0] ?? "Team 1",
    prefixes[1] ?? fromTeams[1] ?? "Team 2",
  ];
}

function rankValue(row: SectionRow, index: number): string {
  if (typeof row.rank === "number" || typeof row.rank === "string") {
    return String(row.rank);
  }
  return String(index + 1);
}

function recordText(row: SectionRow): string | null {
  const wins = row.wins;
  const losses = row.losses;
  if (!hasValue(wins) || !hasValue(losses)) return null;
  return `${formatValue(wins, "wins")}-${formatValue(losses, "losses")}`;
}

function gameCountPhrase(row: SectionRow): string {
  const games = numericValue(row, "games");
  if (games === null) return "games";
  return `${formatValue(games, "games")} ${games === 1 ? "game" : "games"}`;
}

function prefixedRecordText(row: SectionRow, prefix: string): string | null {
  const wins = row[`${prefix}_wins`];
  const losses = row[`${prefix}_losses`];
  if (!hasValue(wins) || !hasValue(losses)) return null;
  return `${formatValue(wins, "wins")}-${formatValue(losses, "losses")}`;
}

function matchupGames(
  row: SectionRow,
  firstPrefix: string,
  secondPrefix: string,
): number | string | null {
  if (hasValue(row.games)) return formatValue(row.games, "games");
  const firstWins = numericValue(row, `${firstPrefix}_wins`);
  const firstLosses = numericValue(row, `${firstPrefix}_losses`);
  if (firstWins !== null && firstLosses !== null) {
    return firstWins + firstLosses;
  }
  const secondWins = numericValue(row, `${secondPrefix}_wins`);
  const secondLosses = numericValue(row, `${secondPrefix}_losses`);
  if (secondWins !== null && secondLosses !== null) {
    return secondWins + secondLosses;
  }
  return null;
}

function rangeFromMetadataOrNotices(
  metadata: ResultMetadata | undefined,
  data: QueryResponse,
): { start: string; end: string } | null {
  const start = metadataText(metadata, "start_season");
  const end = metadataText(metadata, "end_season");
  if (start && end) return { start, end };

  const noticeText = [
    ...data.caveats,
    ...data.notes,
    ...(data.result?.caveats ?? []),
    ...(data.result?.notes ?? []),
  ].join(" ");
  const match = noticeText.match(/\bacross\s+([0-9]{4}-[0-9]{2})\s+to\s+([0-9]{4}-[0-9]{2})\b/i);
  return match ? { start: match[1], end: match[2] } : null;
}

function teamNameFromRow(row: SectionRow): string {
  return (
    textValue(row, "team_name") ??
    textValue(row, "team") ??
    textValue(row, "team_abbr") ??
    "Team"
  );
}

function columnLabel(key: string): string {
  if (RECORD_LABELS[key]) return RECORD_LABELS[key];

  const prefixedPct = key.match(/^(.+)_win_pct$/);
  if (prefixedPct) return `${prefixedPct[1]} Win %`;

  return formatColHeader(key)
    .replace(/\bPts\b/g, "PTS")
    .replace(/\bReb\b/g, "REB")
    .replace(/\bAst\b/g, "AST")
    .replace(/\bFg3m\b/g, "3PM")
    .replace(/\bPct\b/g, "%");
}

function isNumericKey(key: string): boolean {
  return ![
    "team",
    "opponent",
    "record",
    "decade",
    "season_type",
    "seasons",
  ].includes(key);
}

function numericValue(row: SectionRow, key: string): number | null {
  const value = row[key];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function textValue(row: SectionRow | undefined, key: string): string | null {
  const value = row?.[key];
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

function metadataText(
  metadata: ResultMetadata | undefined,
  key: string,
): string | null {
  const value = metadata?.[key];
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

function identityId(value: unknown): number | string | null {
  return typeof value === "number" || typeof value === "string" ? value : null;
}

function hasValue(value: unknown): boolean {
  return value !== null && value !== undefined && value !== "";
}
