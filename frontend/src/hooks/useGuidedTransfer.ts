import { useEffect, useRef, useState } from "react";
import { interpretQuestion } from "../api/client";
import { ApiRequestError } from "../api/requestError";
import type { ResolvedRequest } from "../api/study";
import { isDefinition, readDefinition } from "../lib/definitionText";

// A normalized parser token is not necessarily a literal span of the original.
// Only propose a unique whole phrase. A suggested revision is never executed.
export function withoutClause(text: string, clause?: string) {
  if (!clause?.trim() || isDefinition(text)) return;
  const pattern = clause
    .trim()
    .split(/\s+/)
    .map((s) => s.replace(/[.*+?^{}$()|[\]\\]/g, "\\$&"))
    .join("\\s+");
  const matches = [
    ...text.matchAll(
      new RegExp(
        "(?<![\\p{L}\\p{N}_])" + pattern + "(?![\\p{L}\\p{N}_])",
        "giu",
      ),
    ),
  ];
  if (matches.length !== 1) return;
  const m = matches[0];
  const result = [
    text.slice(0, m.index).trimEnd(),
    text.slice(m.index! + m[0].length).trimStart(),
  ]
    .filter(Boolean)
    .join(" ")
    .trim();
  return result || undefined;
}

type State =
  | { kind: "independent" }
  | { kind: "reading" }
  | { kind: "loaded"; removed?: string }
  | {
      kind: "blocked";
      message: string;
      clause?: string;
      proposal?: { text: string; request: ResolvedRequest };
    };

export function useGuidedTransfer() {
  const [state, set] = useState<State>({ kind: "independent" });
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  function reset() {
    active.current?.abort();
    active.current = null;
    set({ kind: "independent" });
  }
  function accept(
    request: ResolvedRequest,
    open: (q: ResolvedRequest) => void,
    removed?: string,
  ) {
    reset();
    open(request);
    set({ kind: "loaded", removed });
  }
  async function read(text: string, open: (q: ResolvedRequest) => void) {
    reset();
    const control = new AbortController();
    active.current = control;
    const signal = AbortSignal.any([
      control.signal,
      AbortSignal.timeout(18000),
    ]);
    set({ kind: "reading" });
    try {
      const q = isDefinition(text)
        ? readDefinition(text)
        : await interpretQuestion(text, signal);
      if (!control.signal.aborted) accept(q, open);
    } catch (error) {
      if (control.signal.aborted) return;
      const clause =
        error instanceof ApiRequestError && error.problem?.kind === "wording"
          ? error.problem.clause
          : undefined;
      const blocked: State = {
        kind: "blocked",
        clause,
        message: signal.aborted
          ? "This took too long. Your wording is unchanged."
          : error instanceof Error
            ? error.message
            : "Check the wording.",
      };
      set(blocked);
      const revised = withoutClause(text, clause);
      if (!revised) return;
      // A single interpretation-only preview, never a stats request. Keep
      // the existing form and original wording until an explicit removal.
      try {
        const request = await interpretQuestion(revised, signal);
        if (!control.signal.aborted)
          set({ ...blocked, proposal: { text: revised, request } });
      } catch {
        // Incomplete fragments stay blocked. Don't recursively drop other clauses.
      }
    }
  }
  return {
    state,
    read,
    reset,
    accept,
    pending: state.kind === "reading" || state.kind === "blocked",
  };
}
