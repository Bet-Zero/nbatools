import { useState } from "react";
import type { QueryHistoryEntry } from "../api/types";
import { Badge, Button, Card, SectionHeader } from "../design-system";
import { normalizeDisplayMode, type DisplayModeInput } from "../displayMode";
import styles from "./QueryHistory.module.css";

interface Props {
  entries: QueryHistoryEntry[];
  onSelect: (item: QueryHistoryEntry) => void;
  onEdit: (item: QueryHistoryEntry) => void;
  total?: number;
  onClear: () => void;
  onDelete?: (id: number) => void;
  onSave?: (item: QueryHistoryEntry) => void;
  displayMode?: DisplayModeInput;
}

function statusDot(status: string): string {
  if (status === "ok") return styles.okDot;
  if (status === "no_result") return styles.warnDot;
  return styles.errDot;
}

function statusLabel(status: string): string {
  if (status === "ok") return "Successful query";
  if (status === "no_result") return "No-result query";
  return "Failed query";
}

function timeAgo(ts: number): string {
  const seconds = Math.floor((Date.now() - ts) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ago`;
}

export default function QueryHistory({
  entries,
  onSelect,
  onEdit,
  total = entries.length,
  onClear,
  onDelete,
  onSave,
  displayMode,
}: Props) {
  const [confirm, setConfirm] = useState(false);
  const isDebugMode = normalizeDisplayMode(displayMode) === "debug";

  if (entries.length === 0) return null;

  return (
    <Card className={styles.queryHistory} depth="card" padding="md">
      <SectionHeader
        title="History"
        count={`${entries.length} ${entries.length === 1 ? "query" : "queries"}`}
        actions={
          <Button
            type="button"
            aria-label={confirm ? "Confirm clear history" : "Clear history"}
            onClick={() => {
              if (confirm) onClear();
              setConfirm(!confirm);
            }}
            size="sm"
            variant="ghost"
          >
            {confirm ? "Confirm?" : "Clear"}
          </Button>
        }
      />
      {confirm && (
        <p role="status">
          Clear all {total} recent searches, including hidden ones?{" "}
          <button onClick={() => setConfirm(false)}>Cancel</button>
        </p>
      )}
      <div className={styles.list}>
        {entries.map((entry) => (
          <div key={entry.id} className={styles.item}>
            <span
              className={[styles.dot, statusDot(entry.result_status)].join(" ")}
              role="img"
              aria-label={statusLabel(entry.result_status)}
            />
            <span
              className={styles.query}
              aria-label={`Run history query from label: ${entry.query}`}
              onClick={() => onSelect(entry)}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelect(entry);
                }
              }}
              title="Run history query"
            >
              {entry.query}
            </span>
            <span className={styles.meta}>
              {isDebugMode && entry.query_class && (
                <Badge variant="neutral" size="sm">
                  {entry.query_class}
                </Badge>
              )}
              {isDebugMode && entry.route && (
                <Badge variant="accent" size="sm">
                  {entry.route}
                </Badge>
              )}
              <span className={styles.time}>{timeAgo(entry.timestamp)}</span>
            </span>
            <span className={styles.actions}>
              <Button
                type="button"
                className={styles.actionButton}
                onClick={() => onSelect(entry)}
                aria-label={`Run history query: ${entry.query}`}
                title="Run history query"
                size="sm"
                variant="ghost"
              >
                Run
              </Button>
              <Button
                type="button"
                className={styles.actionButton}
                onClick={() => onEdit(entry)}
                aria-label={`Edit history query: ${entry.query}`}
                title="Edit history query"
                size="sm"
                variant="ghost"
              >
                Edit
              </Button>
              {onSave && (
                <Button
                  type="button"
                  className={styles.actionButton}
                  onClick={() => onSave(entry)}
                  aria-label={`Save history query: ${entry.query}`}
                  title="Save history query"
                  size="sm"
                  variant="ghost"
                >
                  Save
                </Button>
              )}
              {onDelete && (
                <Button
                  size="sm"
                  variant="ghost"
                  className={styles.actionButton}
                  aria-label={"Remove history query: " + entry.query}
                  onClick={() => onDelete(entry.id)}
                >
                  Remove
                </Button>
              )}
            </span>
          </div>
        ))}
      </div>
    </Card>
  );
}
