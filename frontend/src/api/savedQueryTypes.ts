import type { GameRequest } from "./search";

export interface Question {
  /** Natural text or the display label for a structured question. */
  query: string;
  /** A resolved request is present only for a structured save. */
  request?: GameRequest;
}

export interface SavedQuery extends Question {
  id: string;
  label: string;
  /** Preserved older draft metadata, never dispatched. */
  route: string | null;
  kwargs: string | null;
  tags: string[];
  pinned: boolean;
  createdAt: number;
  updatedAt: number;
}

export interface SavedQueryInput extends Question {
  label: string;
  route?: string | null;
  kwargs?: string | null;
  tags?: string[];
  pinned?: boolean;
}
