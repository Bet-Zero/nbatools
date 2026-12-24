import { useState } from "react";
import type { SavedQuery, SavedQueryInput } from "../api/savedQueryTypes";
import { savedStore } from "../storage/savedQueryStorage";

type Store = ReturnType<typeof savedStore>;

function memory(queries: SavedQuery[]) {
  let value: string | null = JSON.stringify(queries);
  return savedStore({
    getItem: () => value,
    setItem: (_, next) => {
      value = next;
    },
    removeItem: () => {
      value = null;
    },
  });
}
function load() {
  const store = savedStore();
  try {
    return { queries: store.checked(), store, blocked: false };
  } catch {
    const queries = store.loadSavedQueries();
    return { queries, store: memory(queries), blocked: true };
  }
}

export default function useSavedQueries() {
  const [{ queries, store, blocked }, set] = useState(load);
  const [error, setError] = useState("");

  function change(action: (s: Store) => unknown) {
    let target = store;
    let session = blocked;
    try {
      action(target);
    } catch (first) {
      if (blocked) throw first;
      // Start with the latest valid version if another tab made changes.
      let prior = queries;
      try {
        prior = store.checked();
      } catch {
        /* Keep the last readable state. */
      }
      target = memory(prior);
      action(target);
      session = true;
    }
    const next = target.checked();
    set({ queries: next, store: target, blocked: session });
    setError("");
    return next;
  }
  function write(action: (s: Store) => unknown) {
    try {
      change((s) => {
        const outcome = action(s);
        if (outcome === null || outcome === false)
          throw Error("Question changed elsewhere");
      });
      return true;
    } catch {
      setError(
        "Couldn’t change that saved question. Check its fields and try again.",
      );
      return false;
    }
  }
  const sorted = [...queries].sort((a, b) => {
    if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
    return b.updatedAt - a.updatedAt;
  });

  return {
    queries: sorted,
    blocked,
    error,
    add: (input: SavedQueryInput) => write((s) => s.addSavedQuery(input)),
    restore: (item: SavedQuery) => write((s) => s.restoreSavedQuery(item)),
    update: (id: string, changes: Partial<SavedQueryInput>) =>
      write((s) => s.updateSavedQuery(id, changes)),
    remove: (id: string) => write((s) => s.deleteSavedQuery(id)),
    pin: (id: string) => write((s) => s.togglePin(id)),
    clearAll: () => write((s) => s.clearAllSavedQueries()),
    exportJSON: () => JSON.stringify(queries, null, 2),
    importJSON(json: string) {
      return change((s) => s.importSavedQueries(json)).length - queries.length;
    },
  };
}
