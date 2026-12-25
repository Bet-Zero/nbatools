import { useState, type FormEvent } from "react";
import type { ResolvedRequest } from "../api/study";
import type { SavedQuery, SavedQueryInput } from "../api/savedQueryTypes";
import { Sheet, Toggle } from "./explore/Controls";
import "./explore/library.css";

interface Props {
  /** If set, we are editing an existing query. */
  editing?: SavedQuery | null;
  /** Pre-filled query text for new saves. */
  defaultQuery?: string;
  defaultRequest?: ResolvedRequest;
  error?: string;
  caption?: string;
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
  caption,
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
    <Sheet
      title={editing ? "Edit saved search" : "Save search"}
      close={onCancel}
      className="saveSheet"
    >
      <form className="sheetForm" onSubmit={handleSubmit}>
        <div className="sheetBody sheetFlow">
          {structured && (
            <div className="questionPreview">
              {caption || editing?.caption || query}
            </div>
          )}
          <label>
            Label
            <input
              type="text"
              autoFocus
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              placeholder="e.g. Jokic recent stats"
              autoComplete="off"
              maxLength={Math.max(120, editing?.label.length || 0)}
            />
          </label>
          {!structured && (
            <label>
              Question
              <textarea
                rows={3}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Natural language query"
                autoComplete="off"
              />
            </label>
          )}
          <label>
            Tags <small>Optional, separated by commas</small>
            <input
              type="text"
              value={tagsStr}
              onChange={(e) => setTagsStr(e.target.value)}
              placeholder="e.g. player, season, favorites"
              autoComplete="off"
            />
          </label>
          <Toggle label="Pin to top" checked={pinned} onChange={setPinned} />
          {structured && (
            <small>
              Use Load to change the filters. Reopening a search uses the latest
              available data.
            </small>
          )}
          {error && <p role="alert">{error}</p>}
        </div>
        <div className="sheetActions">
          <button
            type="submit"
            className="primaryAction"
            disabled={!label.trim() || !query.trim()}
          >
            {editing ? "Update" : "Save"}
          </button>
        </div>
      </form>
    </Sheet>
  );
}
