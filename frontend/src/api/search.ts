import { scalarLabels } from "./metricTerms";
/** Shared JSON contract for the compact form, resolved English, saving and paging. */
// Keep common choices first in Guided Search. The catalog supplies all others.
const { pts, ast, reb, ...others } = scalarLabels;
export const metricLabels = {
  pts,
  clutch_events: "Credited clutch actions",
  ast,
  reb,
  ...others,
  minutes: "Minutes",
  fta_rate: "Free throw rate (FTA / FGA)",
  fg_pct: "Field goal %",
  fg3_pct: "Three-point %",
  ft_pct: "Free throw %",
  efg_pct: "Effective FG %",
  ts_pct: "True shooting %",
  game_score: "Game Score",
  double_double: "Double-doubles",
  triple_double: "Triple-doubles",
  margin: "Score margin",
  abs_margin: "Absolute margin",
  final_margin: "Game margin",
  final_abs_margin: "Game margin (absolute)",
  combined_pts: "Combined points",
  opp_pts: "Opponent points",
  win_pct: "Win %",
  usg_pct: "Estimated usage %",
  ast_pct: "Assist %",
  reb_pct: "Rebound %",
  tov_pct: "Turnover %",
  rest: "Rest days",
  rest_advantage: "Rest advantage",
  overtimes: "Overtimes",
  experience_years: "Experience (years)",
  standing_pct: "Standings win %",
  pregame_pct: "Pregame win %",
  conference_rank: "Conference rank",
  division_rank: "Division rank",
  series_game: "Series game number",
  off_rating: "Offensive rating",
  def_rating: "Defensive rating",
  net_rating: "Net rating",
  pace: "Pace",
} as const;
export const dimensions = {
  player: "Player",
  team: "Team",
  opponent: "Opponent",
  venue: "Venue",
  outcome: "Outcome",
  month: "Month",
  season: "Season",
  decade: "Decade",
  game: "Game",
  round: "Playoff round",
  series: "Series",
  conference: "Conference",
  division: "Division",
  role: "Starter / bench",
  position: "Position",
  lineup: "Lineup",
} as const;

export const sources = {
  game: "Box scores",
  clutch: "Clutch events",
  on_off: "On/off court",
  lineup: "Five-player lineups",
} as const;
export type Basis = keyof typeof sources;

export const clutchRule =
  "Clutch actions count with 5:00 or less left in the fourth quarter or overtime and a margin of five points or less immediately before the action.";

export const periods = {
  Q1: "1st quarter",
  Q2: "2nd quarter",
  Q3: "3rd quarter",
  Q4: "4th quarter",
  H1: "1st half",
  H2: "2nd half",
  OT: "Overtime",
} as const;

export const sequences = {
  longest: "Longest streak",
  current: "Current streak",
  runs: "All streaks",
  run_count: "Streak count",
  rolling: "Rolling windows",
} as const;

export const contexts = {
  role: { label: "Role", values: ["starter", "bench"] },
  position: { label: "Position", values: ["G", "F", "C"] },
  rookie: { label: "Rookie", values: ["yes", "no"] },
  conference: { label: "Conference", values: ["East", "West"] },
  division: {
    label: "Division",
    values: [
      "Atlantic",
      "Central",
      "Midwest",
      "Pacific",
      "Northwest",
      "Southeast",
      "Southwest",
    ],
  },
  playoff_team: { label: "Playoff entrant", values: ["yes", "no"] },
  national_tv: { label: "National TV", values: ["yes", "no"] },
  round: {
    label: "Playoff round",
    values: ["First Round", "Second Round", "Conference Finals", "Finals"],
  },
  situation: {
    label: "Series situation",
    values: ["elimination", "closeout", "deciding", "comeback", "clincher"],
  },
} as const;

export type Context = {
  field: keyof typeof contexts;
  value: string;
  side?: Side;
};
export type Metric = keyof typeof metricLabels;
export type Dimension = keyof typeof dimensions;
export type Side = "team" | "opponent";
export type Threshold = {
  stat: Metric;
  min_value?: number | null;
  max_value?: number | null;
  owner?: "subject" | Side;
  strict_min?: boolean;
  strict_max?: boolean;
};
export type PlayerCondition =
  | (Threshold & { owner?: "subject" })
  | (Context & { field: "role" | "position" | "rookie"; side?: "team" });
export type Presence = {
  player_id: number;
  side?: Side;
  state?: "with" | "without" | "missed";
  conditions?: PlayerCondition[];
  reason?: "reported_rest" | null;
};
export type Condition =
  | { wl: "W" | "L" }
  | { venue: "home" | "away" | "neutral" }
  | { side: Side; ids: number[] }
  | Threshold
  | Presence
  | Context
  | { op: "and" | "or" | "not"; conditions: Condition[] };
export type Step = Condition | { last: number };

export type ColumnId = keyof typeof import("./statLines.json");
export type Floor = {
  stat: "games" | "fga" | "fg3a" | "fta";
  minimum: number;
  by: Dimension[];
};
export type Cutoff = {
  column: ColumnId;
  op: "ge" | "gt" | "lt" | "le" | "eq" | "ne";
  value: number;
};
export interface StatLine {
  version: "1";
  measures: ColumnId[];
  minimums: Floor[];
  having: Cutoff[];
  rank_by?: ColumnId;
  within: Dimension[];
  top?: number;
}
export const battleStats = [
  "fg3m",
  "fgm",
  "fga",
  "fg3a",
  "ftm",
  "fta",
  "reb",
  "oreb",
  "dreb",
  "ast",
  "stl",
  "blk",
  "tov",
  "pf",
  "pts",
];
export type WinRank = {
  clock: "as_of" | "entering" | "final";
  size: number;
  order: "desc" | "asc";
};
export type Matchup =
  | { kind: "matrix"; ranking?: WinRank; pair?: [number, number] }
  | {
      kind: "frequency";
      stat: string;
      margin: number;
      exact_margin?: boolean;
      direction: "more" | "fewer";
      denominator: "eligible" | "all";
      lose?: string;
      also_more?: string;
      secondary_margin?: number;
      exact_secondary?: boolean;
      band?: string;
      cuts: number[];
    };
export interface GameRequest {
  matchup?: Matchup;
  analysis?: StatLine;
  season: string;
  season_type: "Regular Season" | "Playoffs";
  end_season?: string | null;
  start_date?: string | null;
  end_date?: string | null;
  subject?: "player" | "team";
  basis?: Basis;
  court_minutes?: "together" | "without" | null;
  period?: keyof typeof periods | null;
  sequence?: keyof typeof sequences | null;
  split_by_player?: number | null;
  split_difference?: "with_minus_without" | "without_minus_with";
  width?: number | null;
  overlap?: boolean;
  player_ids?: number[] | null;
  team_ids?: number[] | null;
  opponent_ids?: number[] | null;
  game_ids?: string[] | null;
  steps: Step[];
  metric: Metric;
  calculation:
    | "average"
    | "total"
    | "count"
    | "games"
    | "high"
    | "low"
    | "record"
    | "rate"
    | "distinct_games"
    | "distinct_players"
    | "team_games"
    | "wins"
    | "losses"
    | "series_wins"
    | "series_losses"
    | "series_count"
    | "titles"
    | "appearances"
    | "drought";
  group_by: Dimension | "player_venue" | "all" | Dimension[];
  minimum: number;
  min_attempts?: number | null;
  rank: "desc" | "asc" | null;
  limit?: number | null;
  include_ties?: boolean | null;
}

export interface SearchPage {
  pair_logs?: boolean;
  order_by?: string;
  request: import("./study").ResolvedRequest;
  view?: string;
  generation?: string;
  offset?: number;
  page_size?: number;
  drill?: number;
}

export interface Sample {
  start_date: string | null;
  end_date: string | null;
  performances: number;
  players: number;
  total: number | null;
  average: number | null;
  games?: number;
  team_games?: number;
  teams?: number;
  wins?: number | null;
  losses?: number | null;
  numerator?: number | null;
  denominator?: number | null;
  totals?: Record<string, number | null>;
}

export type BoxStats = Record<string, number | string | null>;
export interface Participant {
  player_id: number;
  player_name: string | null;
  side: Side;
  participation: "played" | "did_not_play" | "unknown";
  stats: BoxStats;
  appearance_team_abbr?: string | null;
}

export interface Game {
  game_id: string;
  game_date: string;
  team_id: number;
  opponent_team_id: number;
  team_abbr: string;
  opponent_team_abbr: string;
  wl: "W" | "L";
  venue: string;
  pts: number | null;
  ast: number | null;
  reb: number | null;
  player_id?: number | null;
  player_name?: string | null;
  stats?: BoxStats;
  participants?: Participant[];
}

/** One exact game's identity. High/low adds an example tied to the
 * unpaged sample. This never represents a loaded box or list of games. */
export type Performance = Pick<
  Game,
  | "game_id"
  | "game_date"
  | "team_id"
  | "opponent_team_id"
  | "team_abbr"
  | "opponent_team_abbr"
  | "wl"
  | "player_id"
  | "player_name"
> & {
  season: string;
  calculation?: "high" | "low";
  metric?: Metric;
  value?: number;
  index?: number;
  matches?: number;
};

export interface RowEvidence {
  sample_complete: boolean;
  uncertain_measures: string[];
  missing?: string[];
  rate_ranges?: Record<
    string,
    [[number, number] | null, [number, number] | null]
  >;
  eligibility_complete: boolean;
  membership_complete: boolean;
  position_complete: boolean | null;
  ties_complete: boolean | null;
  verified_rank: number | null;
  verified_tied: number | null;
  rank_range: [number, number] | null;
  value_ranges: Partial<Record<string, [number, number]>>;
}

/** A single observed club over the full selected sample.
 * Null rules out inferred club artwork. Older responses omit this field. */
export type SampleClub = {
  team_id: number;
  team_abbr: string;
  first_season: string;
  last_season: string;
};

/** One named subject, including rows not in the displayed page. */
export type GroupClub = SampleClub & { subject: "player" | "team"; id: number };
export interface ResultRow {
  performance?: Performance | null;
  log_metric?: Metric | null;
  club?: SampleClub | null;
  /** Ordinal in the original result before local display sorting. */
  drill_index?: number;
  sample_definition?: GameRequest;
  line?: Record<string, number | null>;
  evidence?: RowEvidence;
  values?: Partial<Record<ColumnId, number | null>>;
  missing?: ColumnId[];
  rate_inputs?: Partial<Record<ColumnId, [number | null, number | null]>>;
  player_id: number | null;
  player_name: string | null;
  venue: string | null;
  sample: Sample;
  game_ids: string[];
  value: number | null | Game[];
  answer_value?: number | null;
  rank: number | null;
  tied: number | null;
  team_id?: number | null;
  team_name?: string | null;
  team_abbrs?: string[];
  group?: Record<string, string | number>;
  label?: string;
}

export interface GameResult {
  /** Confirmed appearances selected by a single last-N step, before later filters. */
  selection_count?: number;
  display_order?: string;
  differences?: Record<string, number>;
  comparison?: {
    first: number;
    second: number;
    differences: Record<string, number>;
    relative: Record<string, number | null>;
  };
  matchup?: {
    eligible: number;
    finals: number;
    unresolved: number;
    ties?: number;
    successes?: number;
    excluded?: number;
    members?: {
      id: number;
      rank?: number;
      wins?: number;
      losses?: number;
      days?: number;
    }[];
    missing_prior?: number;
    cells?: {
      team: number;
      opponent: number;
      wins: number;
      losses: number;
      unknown: number;
    }[];
  };
  counterpart?: GameResult;
  membership_complete?: boolean;
  rank_complete?: boolean | null;
  display_complete?: boolean | null;
  population_note?: string | null;
  sample_clubs?: SampleClub[];
  group_club?: GroupClub;
  population_info?: import("./notes").NoteInfo;
  additional_possible_groups?: number | null;
  possible_entrants?: string[];
  definition_version?: string;
  period_measure?: string;
  qualified_group_count?: number;
  extra_ties?: number;
  request: GameRequest;
  generation: string;
  cutoff: string;
  matched: Sample;
  qualified: Sample;
  group_count: number;
  rows: ResultRow[];
  offset: number;
  page_size: number;
  drill: number | null;
  has_more: boolean;
  unit: string;
  notes: string[];
  note_info?: (import("./notes").NoteInfo | null)[];
  complete?: boolean;
  context_only?: boolean;
  excluded?: number;
  identities?: Pick<Identities, "players" | "teams"> & {
    games?: { id: string; season: string; date: string; clubs: string[] }[];
  };
}
export type SearchInput = SearchPage | { query: string; page_size?: number };

export interface Identity {
  clubs?: string[];
  id: number;
  name: string;
  abbr?: string;
}
export interface Identities {
  split_options?: Record<string, number[]>;
  clubs?: Record<string, string[]>;
  generation: string;
  players: Identity[];
  teams: Identity[];
}
