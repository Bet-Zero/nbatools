import { useRef, useState, type FormEvent } from "react";
import type { ResolvedRequest } from "../api/study";
import type { SavedQuery, SavedQueryInput } from "../api/savedQueryTypes";
import { useModalDialog } from "../hooks/useModalDialog";
import styles from "./SaveQueryDialog.module.css";

interface Props {
  /** If set, we are editing an existing query. */
  editing?: SavedQuery | null;
  /** Pre-filled query text for new saves. */
  defaultQuery?: string;
  defaultRequest?: ResolvedRequest;
  error?: string;
  /** Pre-filled route for structured saves. */
  defaultRoute?: string | null;
  /** Pre-filled kwargs for structured saves. */
  defaultKwargs?: string | null;
  onSave: (input: SavedQueryInput) => void;
  onUpdate?: (id: string, input: Partial<SavedQueryInput>) => void;
  onCancel: () => void;
}

export default function SaveQueryDialog({
  editing,
  defaultQuery = "",
  defaultRequest,
  error,
  defaultRoute = null,
  defaultKwargs = null,
  onSave,
  onUpdate,
  onCancel,
}: Props) {
  const [label, setLabel] = useState(editing?.label ?? "");
  const structured = defaultRequest ?? editing?.request;
  const [query, setQuery] = useState(defaultQuery || editing?.query || "");
  const [tagsStr, setTagsStr] = useState(editing?.tags.join(", ") ?? "");
  const [pinned, setPinned] = useState(editing?.pinned ?? false);
  const dialogRef = useRef<HTMLFormElement>(null);

  useModalDialog({ open: true, dialogRef, onClose: onCancel });

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmedLabel = label.trim();
    const trimmedQuery = query.trim();
    if (!trimmedLabel || !trimmedQuery) return;

    const tags = tagsStr
      .split(",")
      .map((t) => t.trim())
      .filter(Boolean);

    const fields = {
      label: trimmedLabel,
      query: trimmedQuery,
      tags,
      pinned,
      ...(structured ? { request: structured } : {}),
    };
    if (editing && onUpdate) {
      onUpdate(editing.id, fields);
    } else {
      onSave({ ...fields, route: defaultRoute, kwargs: defaultKwargs });
    }
  }

  return (
    <div className={styles.overlay} onClick={onCancel}>
      <form
        ref={dialogRef}
        className={styles.dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby="save-query-dialog-title"
        onSubmit={handleSubmit}
        onClick={(e) => e.stopPropagation()}
      >
        <h3 id="save-query-dialog-title" className={styles.title}>
          {editing ? "Edit Saved Query" : "Save Query"}
        </h3>

        <label className={styles.label} htmlFor="sq-label">
          Label
        </label>
        <input
          data-dialog-initial-focus="true"
          id="sq-label"
          className={styles.input}
          type="text"
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          placeholder="e.g. Jokic recent stats"
          autoComplete="off"
          maxLength={120}
        />

        <label className={styles.label} htmlFor="sq-query">
          Query
        </label>
        <textarea
          rows={structured ? 4 : 2}
          readOnly={Boolean(structured)}
          id="sq-query"
          className={styles.input}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Natural language query"
          autoComplete="off"
        />

        {structured && (
          <p className={styles.hint}>
            Use Load to change filters in the builder. Running a saved query
            uses the latest data. Export JSON to keep this answer.
          </p>
        )}
        <label className={styles.label} htmlFor="sq-tags">
          Tags <span className={styles.hint}>(comma-separated, optional)</span>
        </label>
        <input
          id="sq-tags"
          className={styles.input}
          type="text"
          value={tagsStr}
          onChange={(e) => setTagsStr(e.target.value)}
          placeholder="e.g. player, season, favorites"
          autoComplete="off"
        />

        <label className={styles.checkbox}>
          <input
            type="checkbox"
            checked={pinned}
            onChange={(e) => setPinned(e.target.checked)}
          />
          Pin to top
        </label>

        {error && <p role="alert">{error}</p>}
        <div className={styles.actions}>
          <button type="button" className={styles.cancel} onClick={onCancel}>
            Cancel
          </button>
          <button
            type="submit"
            className={styles.submit}
            disabled={!label.trim() || !query.trim()}
          >
            {editing ? "Update" : "Save"}
          </button>
        </div>
      </form>
    </div>
  );
}
