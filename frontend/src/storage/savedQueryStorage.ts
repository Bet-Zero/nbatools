/**
 * Storage helper for saved queries.
 *
 * Wraps localStorage with a versioned key and typed CRUD operations.
 * All reads/writes are atomic over the full array.
 * This layer is intentionally thin so the persistence backend can be
 * swapped later (IndexedDB, API, etc.) without touching consumers.
 */

import type { SavedQuery, SavedQueryInput } from "../api/savedQueryTypes";

import { record } from "../lib/answerLink";
import { parseQuestion, questionKey } from "./question";

export const MAX_IMPORT_BYTES = 2 * 1024 * 1024;
const STORAGE_KEY = "nbatools_saved_queries_v1";

// ---- helpers ----

function generateId(): string {
  return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
}

// ---- read / write ----

function savedItem(item: unknown): SavedQuery | null {
  if (!record(item)) return null;
  const question = parseQuestion(item);
  if (
    !question ||
    typeof item.id !== "string" ||
    !item.id ||
    item.id.length > 200 ||
    typeof item.label !== "string" ||
    !item.label.trim() ||
    item.label.length > 240 ||
    (item.route != null &&
      (typeof item.route !== "string" || item.route.length > 256)) ||
    (item.kwargs != null &&
      (typeof item.kwargs !== "string" || item.kwargs.length > 16384)) ||
    (item.pinned !== undefined && typeof item.pinned !== "boolean") ||
    (item.tags !== undefined &&
      (!Array.isArray(item.tags) ||
        item.tags.length > 100 ||
        item.tags.some(
          (tag) => typeof tag !== "string" || tag.length > 256,
        ))) ||
    [item.createdAt, item.updatedAt].some(
      (date) =>
        date !== undefined &&
        (typeof date !== "number" ||
          !Number.isSafeInteger(date) ||
          date < 0 ||
          date > 8640000000000000),
    )
  )
    return null;
  return {
    ...question,
    id: item.id,
    label: item.label,
    tags: Array.isArray(item.tags) ? [...new Set<string>(item.tags)] : [],
    pinned: item.pinned === true,
    route: typeof item.route === "string" ? item.route : null,
    kwargs: typeof item.kwargs === "string" ? item.kwargs : null,
    createdAt: typeof item.createdAt === "number" ? item.createdAt : 0,
    updatedAt: typeof item.updatedAt === "number" ? item.updatedAt : 0,
  };
}

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const browser: Store = {
  getItem: (key) => localStorage.getItem(key),
  setItem: (key, value) => localStorage.setItem(key, value),
  removeItem: (key) => localStorage.removeItem(key),
};

/** A failed browser write can be kept in memory without mutating the older
 * persistent copy. Both stores apply the same validation and import limits. */
export function savedStore(storage: Store = browser) {
  function readSaved(writing = false): SavedQuery[] {
    const raw = storage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) throw Error("Invalid saved queries");
    const result = parsed.map(savedItem).filter((item) => item !== null);
    if (writing && result.length !== parsed.length) {
      // Never overwrite older drafts we could not read.
      throw new Error("Some saved questions could not be loaded");
    }
    return result;
  }

  function loadSavedQueries(): SavedQuery[] {
    try {
      return readSaved();
    } catch {
      return [];
    }
  }

  function persist(queries: SavedQuery[]): void {
    if (!queries.every(savedItem))
      throw new Error("Check your question and tags");
    storage.setItem(STORAGE_KEY, JSON.stringify(queries));
  }

  // ---- CRUD ----

  function addSavedQuery(input: SavedQueryInput): SavedQuery {
    const now = Date.now();
    const entry: SavedQuery = {
      id: generateId(),
      label: input.label,
      query: input.query,
      lastScope: input.lastScope,
      caption: input.caption,
      request: input.request,
      route: input.route ?? null,
      kwargs: input.kwargs ?? null,
      tags: input.tags ?? [],
      pinned: input.pinned ?? false,
      createdAt: now,
      updatedAt: now,
    };
    const queries = readSaved(true);
    queries.push(entry);
    persist(queries);
    return entry;
  }

  function restoreSavedQuery(item: SavedQuery) {
    const queries = readSaved(true);
    if (queries.some((q) => q.id === item.id))
      throw Error("This question is already present.");
    persist([...queries, item]);
  }

  function updateSavedQuery(
    id: string,
    updates: Partial<SavedQueryInput>,
  ): SavedQuery | null {
    const queries = readSaved(true);
    const idx = queries.findIndex((q) => q.id === id);
    if (idx === -1) return null;
    const existing = queries[idx];
    const updated: SavedQuery = {
      ...existing,
      label: updates.label ?? existing.label,
      query: updates.query ?? existing.query,
      caption:
        updates.caption ??
        (questionKey({ ...existing, ...updates }) === questionKey(existing)
          ? existing.caption
          : undefined),
      lastScope:
        updates.lastScope ??
        (questionKey({ ...existing, ...updates }) === questionKey(existing)
          ? existing.lastScope
          : undefined),
      request: updates.request ?? existing.request,
      route:
        updates.route !== undefined ? (updates.route ?? null) : existing.route,
      kwargs:
        updates.kwargs !== undefined
          ? (updates.kwargs ?? null)
          : existing.kwargs,
      tags: updates.tags ?? existing.tags,
      pinned: updates.pinned ?? existing.pinned,
      updatedAt: Date.now(),
    };
    queries[idx] = updated;
    persist(queries);
    return updated;
  }

  function deleteSavedQuery(id: string): boolean {
    const queries = readSaved(true);
    const filtered = queries.filter((q) => q.id !== id);
    if (filtered.length === queries.length) return false;
    persist(filtered);
    return true;
  }

  function togglePin(id: string): SavedQuery | null {
    const queries = readSaved(true);
    const entry = queries.find((q) => q.id === id);
    if (!entry) return null;
    entry.pinned = !entry.pinned;
    entry.updatedAt = Date.now();
    persist(queries);
    return entry;
  }

  function clearAllSavedQueries(): void {
    storage.removeItem(STORAGE_KEY);
  }

  // ---- import / export ----

  function exportSavedQueries(): string {
    return JSON.stringify(loadSavedQueries(), null, 2);
  }

  function importSavedQueries(json: string): SavedQuery[] {
    if (new TextEncoder().encode(json).length > MAX_IMPORT_BYTES)
      throw Error("File too large");
    const incoming: unknown = JSON.parse(json);
    if (!Array.isArray(incoming)) throw new Error("Expected a JSON array");
    if (incoming.length > 1000) throw Error("Too many questions");
    const existing = readSaved(true);
    const ids = new Set(existing.map((item) => item.id));
    let valid = 0;
    for (const value of incoming) {
      const item = savedItem(value);
      if (!item) continue;
      valid++;
      if (ids.has(item.id)) continue;
      existing.push(item);
      ids.add(item.id);
    }
    if (incoming.length && !valid) throw Error("No valid questions");
    persist(existing);
    return existing;
  }
  return {
    addSavedQuery,
    clearAllSavedQueries,
    deleteSavedQuery,
    exportSavedQueries,
    importSavedQueries,
    loadSavedQueries,
    restoreSavedQuery,
    togglePin,
    updateSavedQuery,
    checked: () => readSaved(true),
  };
}
export const {
  addSavedQuery,
  clearAllSavedQueries,
  deleteSavedQuery,
  exportSavedQueries,
  importSavedQueries,
  loadSavedQueries,
  restoreSavedQuery,
  togglePin,
  updateSavedQuery,
} = savedStore();
