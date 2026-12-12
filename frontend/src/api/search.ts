/** The same structured request is used for a new search, paging and inspection. */
export const metricLabels = {
  pts: "Points",
  ast: "Assists",
  reb: "Rebounds",
} as const;

export type Metric = keyof typeof metricLabels;
export type Threshold = {
  stat: Metric;
  min_value?: number | null;
  max_value?: number | null;
};
export type Step = { wl: "W" | "L" } | { last: number } | Threshold;

export interface GameRequest {
  season: string;
  season_type: "Regular Season" | "Playoffs";
  player_ids?: number[] | null;
  steps: Step[];
  metric: Metric;
  calculation: "average" | "total" | "count" | "games";
  group_by: "player" | "player_venue";
  minimum: number;
  rank: "desc" | "asc" | null;
  limit?: number | null;
}

export interface SearchPage {
  request: GameRequest;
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
}

export interface ResultRow {
  player_id: number;
  player_name: string;
  venue: string | null;
  sample: Sample;
  game_ids: string[];
  value: number | null | Game[];
  rank: number | null;
  tied: number;
}

export interface GameResult {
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
}

export type SearchInput = SearchPage | { query: string };
