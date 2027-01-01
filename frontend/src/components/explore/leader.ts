import { sampleClubs } from "../../lib/artworkEras";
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
          sampleClubs(item.row).some((t) => normalize(t) === key),
      )
    : -1;
}
export function club(row: ResultRow) {
  const codes = sampleClubs(row);
  return codes.length === 1 ? codes[0] : undefined;
}
