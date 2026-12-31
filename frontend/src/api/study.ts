import type {
  Cutoff,
  Dimension,
  Floor,
  GameRequest,
  GameResult,
  Step,
  Game,
} from "./search";

export type Test = { column: string; op: Cutoff["op"]; value: string | number };
export type Formula = {
  id: string;
  op:
    | "difference"
    | "ratio"
    | "share"
    | "per_minute"
    | "change"
    | "count_if"
    | "sum"
    | "product";
  args?: (string | number)[];
  tests?: Test[];
};
export type Ranking = {
  column: string;
  order: "asc" | "desc";
  within?: string[];
  /** Display one participant after ranking the entire qualifying field. */
  focus_id?: number;
  top?: number;
  percentile?: boolean;
  weight?: string;
};
export type Binding = { stage: string; on: Record<string, string> };
export type Boundary = Binding & {
  column: string;
  op: "gt" | "ge" | "lt" | "le";
};
export type Clock = {
  mode: "first" | "last" | "rolling" | "running" | "before_move" | "after_move";
  size?: number;
  clock?: "appearance" | "team" | "calendar";
  reset?: "season" | "career" | "sample";
  min_age?: number;
  max_age?: number;
  max_gap?: number;
  after?: Step[];
};
export type Aggregate = {
  id: string;
  op: "count" | "distinct" | "mean" | "median" | "sum" | "sd" | "min" | "max";
  column?: string;
  weight?: string;
};
export type Common = {
  name: string;
  compute?: Formula[];
  having?: Test[];
  rank?: Ranking;
};
export type Source = Pick<GameRequest, "season" | "season_type" | "end_season">;
export type Period = NonNullable<GameRequest["period"]>;
export type PeriodScope = Period | "quarters" | "halves";
export type Basis = "game" | "shots" | "clutch";
export type ShotScope = {
  zone?:
    | "all"
    | "two"
    | "three"
    | "corner"
    | "left_corner"
    | "right_corner"
    | "above_break";
  period?: Period;
  clutch?: boolean;
  assisted_by?: number[];
};
export type StudyDimension = Dimension | "period" | "period_result" | "passer";
export type StudyFloor = Omit<Floor, "by"> & { by: StudyDimension[] };
export type GameStage = Common &
  Source &
  Pick<
    GameRequest,
    | "subject"
    | "start_date"
    | "end_date"
    | "player_ids"
    | "team_ids"
    | "opponent_ids"
    | "game_ids"
  > & {
    kind: "games";
    basis?: Basis;
    period?: PeriodScope;
    shots?: ShotScope;
    steps?: Step[];
    opposed?: boolean;
    member?: Binding;
    boundary?: Boundary;
    window?: Clock;
    by?: StudyDimension[];
    bands?: { stat: string; id: string; cuts: number[] }[];
    grid?: boolean;
    subtotals?: string[];
    measures: string[];
    minimums?: StudyFloor[];
  };
export type RatingStage = Common &
  Source & { kind: "ratings"; player_ids?: number[]; measures: string[] };
export type SummaryStage = Common & {
  kind: "summary";
  source: string;
  by: string[];
  count_empty?: boolean;
  metrics: Aggregate[];
};
export type MatchStage = Common & {
  kind: "match";
  left: string;
  right: string;
  on: string[];
  mode?: "pair" | "benchmark";
};
export type Stage =
  | GameStage
  | RatingStage
  | MatchStage
  | SummaryStage
  | (Common & { kind: "derive"; source: string });
export type StudyRequest = { version: "2"; stages: Stage[] };
export type ResolvedRequest = GameRequest | StudyRequest;
export type SearchResult = GameResult | StudyResult;
export function isStudy(r: ResolvedRequest): r is StudyRequest {
  return "stages" in r;
}
export type Identity = {
  keys: Record<string, string | number>;
  labels: Record<string, string | number>;
};
export type StudyRow = Identity & {
  drill_index?: number;
  rank: number | null;
  tied: number | null;
  values: Record<string, number | string | null>;
  missing: string[];
  context: Record<string, string | boolean | number>;
  rate_inputs: Record<string, [number | null, number | null]>;
  evidence: {
    uncertain_measures: string[];
    eligibility_complete: boolean;
    membership_complete: boolean;
    position_complete: boolean | null;
    ties_complete: boolean | null;
    verified_rank: number | null;
    verified_tied: number | null;
    rank_range: [number, number] | null;
    value_ranges: Record<string, [string | number, string | number]>;
    outcomes?: StudyRow["values"][];
    rate_ranges?: Record<
      string,
      [[number, number] | null, [number, number] | null]
    >;
  };
};
type Link = { stage: string; row: StudyRow };
export type Action = {
  action_number: number;
  source_order_number: number;
  period: number;
  clock_seconds_remaining: number;
  team_id: number;
  player_id: number | null;
  player_name: string | null;
  action_type: string;
  before_score_home: number;
  before_score_away: number;
  score_home: number;
  score_away: number;
  area?: string | null;
  passer_id?: number | null;
  passer_name?: string | null;
  pts: number;
  fga?: boolean;
  fgm: boolean;
  fg3a?: boolean;
  fg3m: boolean;
  ftm?: boolean;
  fta?: boolean;
  tov?: boolean;
};
export type Support = {
  action?: Action;
  stage: string;
  game?: Game;
  rating?: StudyRow;
  context?: Record<string, string | number | null>;
  links?: Link[];
};
type Coverage = {
  complete: boolean;
  membership_complete: boolean;
  rank_complete: boolean | null;
  additional_possible_groups: number | null;
};
export type StudyResult = Coverage & {
  order_by?: string;
  leaders?: StudyRow[];
  request: StudyRequest;
  generation: string;
  cutoff: string;
  definition_version: string;
  view: string;
  stages: (Coverage & {
    name: string;
    kind: Stage["kind"];
    basis?: Basis;
    period?: PeriodScope;
    keys: string[];
    parents: string[];
    groups: number;
    inputs: number;
    cutoff: string | null;
    excluded: Record<string, number>;
    notes: string[];
  })[];
  group_count: number;
  offset: number;
  page_size: number;
  has_more: boolean;
  drill: number | null;
  support: {
    count: number;
    records: Support[];
    links: Link[];
    linked_groups: number;
    scope?: string | null;
  } | null;
  notes: string[];
  unmatched: Record<string, Identity[]>;
  possible_entrants: Identity[];
  withheld?: Identity[];
  columns: Record<
    string,
    {
      label: string;
      unit: string;
      precision: number;
      dimension: string;
      definition?: string;
      denominator?: string;
    }
  >;
  rows: StudyRow[];
};
