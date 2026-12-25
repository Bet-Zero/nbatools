import type { ResolvedRequest } from "./study";

export interface Question {
  /** Natural text or the display label for a structured question. */
  query: string;
  /** Local comparison only. Never sent to the engine or placed in a link. */
  lastScope?: string;
  /** Optional local caption with the names seen when this definition ran.
   * Never used to execute, deduplicate, link or reinterpret the request. */
  caption?: string;
  /** A resolved request is present only for a structured save. */
  request?: ResolvedRequest;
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
