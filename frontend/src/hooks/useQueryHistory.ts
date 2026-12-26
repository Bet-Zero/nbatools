import { useState } from "react";
import type { Identity, SearchResult } from "../api/study";
import type { SearchInput } from "../api/search";
import type { QueryHistoryEntry } from "../api/types";
import { record } from "../lib/answerLink";
import {
  parseQuestion,
  questionFor,
  questionKey,
  withScope,
} from "../storage/question";

const KEY = "nbatools_history_v1";
const LIMIT = 20;

function load() {
  try {
    const data: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    if (!Array.isArray(data)) throw Error("Unreadable history");
    const entries = data
      .slice(0, LIMIT)
      .flatMap((item): QueryHistoryEntry[] => {
        const question = parseQuestion(item);
        if (
          !question ||
          !record(item) ||
          typeof item.timestamp !== "number" ||
          !Number.isSafeInteger(item.timestamp)
        )
          return [];
        return [
          {
            ...question,
            id: item.timestamp,
            timestamp: item.timestamp,
            route: null,
            query_class: null,
            result_status:
              item.result_status === "no_result" ? "no_result" : "ok",
          },
        ];
      });
    return {
      entries,
      blocked: entries.length !== Math.min(LIMIT, data.length),
    };
  } catch {
    return { entries: [] as QueryHistoryEntry[], blocked: true };
  }
}

export default function useQueryHistory() {
  const [initial] = useState(load);
  const [history, setHistory] = useState(initial.entries);
  const [storageError, setStorageError] = useState(initial.blocked);
  function persist(next: QueryHistoryEntry[], explicitClear = false) {
    setHistory(next);
    if (storageError && !explicitClear) return;
    try {
      if (next.length) localStorage.setItem(KEY, JSON.stringify(next));
      else localStorage.removeItem(KEY);
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
  }
  function addEntry(
    input: SearchInput,
    result: SearchResult,
    focusIdentity?: Identity,
  ) {
    // Keep moving English dates moving, even for multi-stat and staged searches.
    // Saves and history share the same rule for a fixed definition.
    const question = withScope(
      questionFor("query" in input ? input : { request: result.request }),
      result,
      focusIdentity,
    );
    const now = Date.now();
    const entry: QueryHistoryEntry = {
      ...question,
      id: now,
      timestamp: now,
      route: null,
      query_class: null,
      result_status: result.group_count ? "ok" : "no_result",
    };
    const key = questionKey(question);
    const prior = history.filter((item) => questionKey(item) !== key);
    persist([entry, ...prior].slice(0, LIMIT));
  }
  return {
    history,
    addEntry,
    clearHistory: () => persist([], true),
    removeEntry: (id: number) =>
      persist(history.filter((item) => item.id !== id)),
    storageError,
  };
}
