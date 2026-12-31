import type { ResultRow } from "../../api/search";
import { normalize } from "../builder/inputs";
import type { SampleRow } from "./logs";

/** Jump to a row while keeping its position and neighbours in the ranking. */
export function findRow(items: SampleRow[], text: string) {
  const key = normalize(text.trim());
  return key
    ? items.findIndex(
        (item) =>
          normalize(item.label).includes(key) ||
          item.row.team_abbrs?.some((t) => normalize(t) === key),
      )
    : -1;
}
export function club(row: ResultRow) {
  return row.team_abbrs?.length === 1 ? row.team_abbrs[0] : undefined;
}
