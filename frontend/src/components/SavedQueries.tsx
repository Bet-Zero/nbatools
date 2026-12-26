import { localTitle, localScope } from "../storage/question";
import { useRef, useState } from "react";
import type { SavedQuery, SavedQueryInput } from "../api/savedQueryTypes";
import Icon from "./explore/Icon";
import { download } from "../lib/resultExport";
import { MAX_IMPORT_BYTES } from "../storage/savedQueryStorage";
import SaveQueryDialog from "./SaveQueryDialog";
import "./explore/library.css";

interface Props {
  queries: SavedQuery[];
  onRun?: (item: SavedQuery) => void;
  onEdit: (item: SavedQuery) => void;
  onSave: (input: SavedQueryInput) => void;
  onUpdate: (id: string, updates: Partial<SavedQueryInput>) => boolean | void;
  onDelete: (id: string) => void;
  onPin: (id: string) => void;
  total?: number;
  error?: string;
  onClearAll: () => void;
  onExport: () => string;
  onImport: (json: string) => number | void;
}

function timeLabel(ts: number): string {
  return new Date(ts).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export default function SavedQueries({
  queries,
  onRun,
  onEdit,
  onSave,
  onUpdate,
  onDelete,
  onPin,
  total = queries.length,
  error,
  onClearAll,
  onExport,
  onImport,
}: Props) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [filterTag, setFilterTag] = useState<string | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);
  const [importStatus, setImportStatus] = useState<{
    kind: "success" | "error";
    message: string;
  } | null>(null);
  const importRef = useRef<HTMLInputElement>(null);

  // Collect all tags for the filter bar
  const allTags = Array.from(new Set(queries.flatMap((q) => q.tags))).sort();

  // Apply tag filter
  const visible = filterTag
    ? queries.filter((q) => q.tags.includes(filterTag))
    : queries;

  const editingQuery = editingId
    ? (queries.find((q) => q.id === editingId) ?? null)
    : null;

  function handleExport() {
    download(onExport(), "nbatools-saved-queries.json", "application/json");
  }

  function handleImportClick() {
    setImportStatus(null);
    importRef.current?.click();
  }

  function handleImportFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > MAX_IMPORT_BYTES) {
      setImportStatus({
        kind: "error",
        message: "Import failed. Choose a file up to 2 MB.",
      });
      e.target.value = "";
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const count = onImport(reader.result as string);
        setFilterTag(null);
        setImportStatus({
          kind: "success",
          message:
            typeof count === "number"
              ? "Added " +
                count +
                " saved questions. Duplicates and invalid entries were skipped."
              : "Imported saved queries.",
        });
      } catch {
        setImportStatus({
          kind: "error",
          message: "Import failed. Choose a valid saved-query JSON export.",
        });
      }
    };
    reader.onerror = () => {
      setImportStatus({
        kind: "error",
        message: "Import failed. Choose a readable JSON file.",
      });
    };
    reader.readAsText(file);
    // Reset so re-importing the same file works
    e.target.value = "";
  }

  function handleClearAll() {
    if (!confirmClear) {
      setConfirmClear(true);
      return;
    }
    onClearAll();
    setConfirmClear(false);
    setImportStatus(null);
  }

  const sorted = [...visible].sort(
    (a, b) => Number(b.pinned) - Number(a.pinned) || b.updatedAt - a.updatedAt,
  );
  return (
    <div className="searchList">
      {allTags.length > 0 && (
        <div className="tagFilter" role="group" aria-label="Filter by tag">
          <button
            type="button"
            aria-label="Show all saved queries"
            aria-pressed={filterTag === null}
            onClick={() => setFilterTag(null)}
          >
            All
          </button>
          {allTags.map((tag) => (
            <button
              type="button"
              key={tag}
              aria-label={"Filter saved queries by tag: " + tag}
              aria-pressed={filterTag === tag}
              onClick={() => setFilterTag(tag)}
            >
              {tag}
            </button>
          ))}
        </div>
      )}
      {!total ? (
        <div className="searchEmpty">
          <strong>No saved queries yet</strong>
          <p>Save queries you use often for quick access.</p>
        </div>
      ) : (
        !visible.length && (
          <div className="searchEmpty">
            No matching searches.
            {filterTag && (
              <button type="button" onClick={() => setFilterTag(null)}>
                Show All
              </button>
            )}
          </div>
        )
      )}
      {sorted.map((sq, i) => {
        const text = localTitle(sq);
        const title =
          sq.label === sq.query || sq.label === sq.caption ? text : sq.label;
        const query = text !== title && !text.startsWith(title) ? text : "";
        const edit = () => setEditingId(sq.id);
        return (
          <div key={sq.id}>
            {(!i || sq.pinned !== sorted[i - 1].pinned) && (
              <h3>{sq.pinned ? "Pinned" : "Saved searches"}</h3>
            )}
            <div className="searchEntry">
              <span
                className="entryIcon"
                role={sq.pinned ? "img" : undefined}
                aria-label={sq.pinned ? "Pinned query" : undefined}
                title={sq.pinned ? "Pinned" : "Saved"}
              >
                <Icon name={sq.pinned ? "pin" : "bookmark"} size={16} />
              </span>
              <button
                type="button"
                className="entryMain"
                aria-label={
                  (onRun ? "Run" : "Load") + " saved query from label: " + title
                }
                title={onRun ? "Run query" : "Load saved query"}
                onClick={() => (onRun ?? onEdit)(sq)}
              >
                <b>{title}</b>
                {query && <small>{query}</small>}
                {sq.lastScope && (
                  <small title={sq.lastScope}>{localScope(sq)}</small>
                )}
                {sq.tags.length > 0 && (
                  <span className="entryTags">
                    {sq.tags.map((tag) => (
                      <span key={tag}>{tag}</span>
                    ))}
                  </span>
                )}
              </button>
              <details className="entryOptions" name="saved-options">
                <summary aria-label={"Manage " + title}>
                  <Icon name="more" size={19} />
                </summary>
                <div>
                  <small>
                    {timeLabel(sq.updatedAt)}{" "}
                    {sq.route && <span>{sq.route}</span>}
                  </small>
                  <button
                    type="button"
                    onClick={() => onEdit(sq)}
                    aria-label={"Load saved query into query bar: " + title}
                    title="Load into query bar"
                  >
                    Load
                  </button>
                  <button
                    type="button"
                    onClick={() => onPin(sq.id)}
                    aria-label={
                      (sq.pinned ? "Unpin" : "Pin") + " saved query: " + title
                    }
                    title={sq.pinned ? "Unpin" : "Pin"}
                  >
                    {sq.pinned ? "Unpin" : "Pin"}
                  </button>
                  <button
                    type="button"
                    onClick={edit}
                    aria-label={"Edit saved query: " + title}
                    title="Edit saved query"
                  >
                    Edit
                  </button>
                  <button
                    type="button"
                    onClick={() => onDelete(sq.id)}
                    className="removeQuery"
                    aria-label={"Delete saved query: " + title}
                    title="Delete saved query"
                  >
                    Delete
                  </button>
                </div>
              </details>
            </div>
          </div>
        );
      })}
      <details className="manageList">
        <summary>
          Manage saved searches{" "}
          <span>
            {total} {total === 1 ? "query" : "queries"}
          </span>
        </summary>
        <div>
          <button
            type="button"
            aria-label="Import saved queries from JSON"
            title="Import saved queries from JSON"
            onClick={handleImportClick}
          >
            Import
          </button>
          <input
            ref={importRef}
            type="file"
            accept=".json"
            aria-label="Saved query JSON file"
            hidden
            onChange={handleImportFile}
          />
          {total > 0 && (
            <>
              <button
                type="button"
                onClick={handleExport}
                aria-label={
                  "Export " +
                  total +
                  " saved " +
                  (total === 1 ? "query" : "queries") +
                  " as JSON"
                }
                title="Export saved queries as JSON"
              >
                Export
              </button>
              <button
                type="button"
                onClick={handleClearAll}
                className="removeQuery"
                aria-label={
                  confirmClear
                    ? "Confirm delete all saved queries"
                    : "Delete all saved queries"
                }
                title="Delete all saved queries"
              >
                {confirmClear ? "Confirm?" : "Clear All"}
              </button>
            </>
          )}
        </div>
        {confirmClear && (
          <p role="status">
            This removes all {total} saved questions, including hidden ones.{" "}
            <button type="button" onClick={() => setConfirmClear(false)}>
              Cancel
            </button>
          </p>
        )}
      </details>
      {importStatus && (
        <p role={importStatus.kind === "error" ? "alert" : "status"}>
          {importStatus.message}
        </p>
      )}
      {editingQuery && (
        <SaveQueryDialog
          editing={editingQuery}
          error={error}
          onSave={onSave}
          onUpdate={(id, updates) => {
            if (onUpdate(id, updates) !== false) setEditingId(null);
          }}
          onCancel={() => setEditingId(null)}
        />
      )}
    </div>
  );
}
