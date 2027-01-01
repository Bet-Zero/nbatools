import type { Answer } from "./explore/answer";
import { fileReadings } from "./explore/answerTable";
import type { SearchResult } from "../api/study";
import { Button } from "../design-system";
import { shownLog } from "../lib/search";
import { shareUrl } from "../lib/answerLink";
import { download, exportScope, report } from "../lib/resultExport";
import CopyButton from "./CopyButton";
import styles from "./ResultActions.module.css";

const formats = {
  csv: { label: "CSV", type: "text/csv" },
  txt: { label: "Text", type: "text/plain" },
  json: { label: "JSON", type: "application/json" },
};

export default function PageActions({
  result,
  description,
  facts,
}: {
  facts?: Answer;
  result: SearchResult;
  description?: string;
}) {
  const link = shareUrl(result);
  const empty =
    !result.group_count && !result.rows.length && result.drill == null;
  const scope = (empty && description) || exportScope(result);
  return (
    <div className={styles.actions}>
      {link && (
        <CopyButton key={link} text={link} label="Copy link" variant="share" />
      )}
      {"display_order" in result && result.display_order && (
        <small>
          The link opens the original order. Exports keep this sort.
        </small>
      )}
      <details>
        <summary>Export</summary>
        <div className={styles.export}>
          <p>
            {scope}
            {!empty && ". Full sample figures are retained."}
          </p>
          {!("view" in result) &&
            result.request.basis !== "lineup" &&
            !shownLog(result) &&
            result.rows.some((row) => row.sample.performances > 0) && (
              <p>
                Open a group to export individual{" "}
                {result.request.period && result.request.period !== "OT"
                  ? "periods"
                  : "games"}
                .
              </p>
            )}
          {Object.entries(formats).map(([ext, { label, type }]) => (
            <Button
              key={ext}
              size="sm"
              aria-label={"Export " + label}
              onClick={() =>
                download(
                  report(
                    result,
                    ext as keyof typeof formats,
                    scope,
                    fileReadings(result, facts),
                  ),
                  "nbatools-" + result.cutoff + "." + ext,
                  type,
                )
              }
            >
              {label}
            </Button>
          ))}
        </div>
      </details>
    </div>
  );
}
