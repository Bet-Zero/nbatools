import { useState } from "react";
import { isStudy, type SearchResult } from "../api/study";
import type { SearchInput } from "../api/search";
import type { QueryHistoryEntry } from "../api/types";
import { record } from "../lib/answerLink";
import { parseQuestion, questionFor } from "../storage/question";

const KEY = "nbatools_history_v1";
const LIMIT = 20;

function load(): QueryHistoryEntry[] {
  try {
    const data: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    if (!Array.isArray(data)) return [];
    return data.slice(0, LIMIT).flatMap((item): QueryHistoryEntry[] => {
      const question = parseQuestion(item);
      if (!question || !record(item) || typeof item.timestamp !== "number")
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
  } catch {
    return [];
  }
}

export default function useQueryHistory() {
  const [history, setHistory] = useState(load);
  const [storageError, setStorageError] = useState(false);
  function persist(next: QueryHistoryEntry[]) {
    setHistory(next);
    try {
      if (next.length) localStorage.setItem(KEY, JSON.stringify(next));
      else localStorage.removeItem(KEY);
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
  }
  function addEntry(input: SearchInput, result: SearchResult) {
    // The engine returns canonical settings including defaults. A rerun from
    // storage must deduplicate with the original form submission.
    const question = questionFor(
      "query" in input && !isStudy(result.request) && !result.request.analysis
        ? input
        : { request: result.request },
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
    const prior = history.filter(
      (item) =>
        item.query !== question.query ||
        JSON.stringify(item.request) !== JSON.stringify(question.request),
    );
    persist([entry, ...prior].slice(0, LIMIT));
  }
  return {
    history,
    addEntry,
    clearHistory: () => persist([]),
    removeEntry: (id: number) =>
      persist(history.filter((item) => item.id !== id)),
    storageError,
  };
}
