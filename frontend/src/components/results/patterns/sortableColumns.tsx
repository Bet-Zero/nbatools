import type { GroupSort } from "../../../lib/groupDisplay";
import type { ResultTableColumn } from "../primitives/ResultTable";
import styles from "./GameAnswer.module.css";

export type Sorting = {
  sort?: GroupSort;
  sortBy: (column: string, label: string) => void;
};
export function sortableColumns<Row>(
  columns: ResultTableColumn<Row>[],
  sorting?: Sorting,
) {
  return columns.map((column): ResultTableColumn<Row> => {
    // A pair of inputs has no single scalar order. A rank is the original
    // placement and never changes with presentation order.
    if (
      !sorting ||
      ["rank", "basis", "outcome"].includes(column.key) ||
      typeof column.header !== "string"
    )
      return column;
    const label = column.header;
    const active = sorting.sort?.column === column.key;
    const ascending = sorting.sort?.ascending;
    return {
      ...column,
      sort: !active ? "none" : ascending ? "ascending" : "descending",
      header: (
        <button
          type="button"
          className={styles.sort}
          aria-description={
            column.key === "wl"
              ? "Sort by signed final score margin"
              : undefined
          }
          onClick={() => sorting.sortBy(column.key, label)}
        >
          {label}
          <span aria-hidden="true">
            {active ? (ascending ? " ↑" : " ↓") : " ↕"}
          </span>
        </button>
      ),
    };
  });
}
