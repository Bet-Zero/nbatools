import { useState } from "react";
import type { SavedQueryInput } from "../api/savedQueryTypes";
import {
  addSavedQuery,
  clearAllSavedQueries,
  deleteSavedQuery,
  exportSavedQueries,
  importSavedQueries,
  loadSavedQueries,
  togglePin,
  updateSavedQuery,
} from "../storage/savedQueryStorage";

export default function useSavedQueries() {
  const [queries, setQueries] = useState(loadSavedQueries);
  const [error, setError] = useState("");

  function write(action: () => unknown) {
    try {
      action();
      setQueries(loadSavedQueries());
      setError("");
      return true;
    } catch {
      setError(
        "Couldn’t change your saved questions. Check your browser storage and try again.",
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
    error,
    add: (input: SavedQueryInput) => write(() => addSavedQuery(input)),
    update: (id: string, changes: Partial<SavedQueryInput>) =>
      write(() => updateSavedQuery(id, changes)),
    remove: (id: string) => write(() => deleteSavedQuery(id)),
    pin: (id: string) => write(() => togglePin(id)),
    clearAll: () => write(clearAllSavedQueries),
    exportJSON: exportSavedQueries,
    importJSON(json: string) {
      const result = importSavedQueries(json);
      setQueries(result);
      setError("");
      return result.length - queries.length;
    },
  };
}
