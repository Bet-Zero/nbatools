import { it, expect } from "vitest";
import { newStudy, examples } from "../components/study/examples";
import { readDefinition, definitionText, isDefinition } from "./definitionText";
import { newRequest } from "./search";
it.each(Object.keys(examples))("round-trips every operation in %s", (label) => {
  const q = newStudy(label);
  expect(readDefinition(definitionText(q))).toEqual(q);
});
it("allows one edit without changing the two stage minimums or join", () => {
  const q = newStudy();
  const text = definitionText(q);
  expect(isDefinition(text)).toBe(true);
  expect(isDefinition("Who scored the most points?")).toBe(false);
  const edited = readDefinition(
    text.replace("Top ranks = 10", "Top ranks = 7"),
  );
  const copy = structuredClone(q);
  copy.stages.at(-1)!.rank!.top = 7;
  expect(edited).toEqual(copy);
});
it("preserves a game's leading zeros, ordering and exact thresholds", () => {
  const q = {
    ...newRequest(),
    game_ids: ["0022500003"],
    steps: [
      { last: 10 },
      { wl: "W" as const },
      { stat: "pts" as const, min_value: 0, max_value: 0 },
    ],
  };
  expect(readDefinition(definitionText(q))).toEqual(q);
});
it.each([
  "Season = 2013-14",
  "Where in order = (",
  "Percentile",
  "Unknown = 0",
  "__proto__ = value",
  "Constructor = value",
  "Metric = pts",
])("rejects rather than ignoring %s", (bad) => {
  expect(() =>
    readDefinition(definitionText(newRequest()) + "\n" + bad),
  ).toThrow();
});
it("retains the difference between a historical cap and a rank cutoff", () => {
  const legacy = { ...newRequest(), rank: "desc" as const, limit: 1 };
  const through = { ...legacy, include_ties: true };
  expect(readDefinition(definitionText(legacy))).toEqual(legacy);
  expect(readDefinition(definitionText(through))).toEqual(through);
  expect(() =>
    readDefinition(definitionText({ ...through, rank: null })),
  ).toThrow();
  expect(() =>
    readDefinition(definitionText({ ...through, limit: undefined })),
  ).toThrow();
});
it("retains ordered rotation subjects and rejects scoring on shared stints", () => {
  const q = {
    ...newRequest(),
    basis: "on_off" as const,
    court_minutes: "without" as const,
    player_ids: [23, 17],
    game_ids: ["0022500003"],
    metric: "minutes" as const,
    calculation: "total" as const,
  };
  expect(readDefinition(definitionText(q))).toEqual(q);
  expect(() =>
    readDefinition(definitionText({ ...q, metric: "plus_minus" })),
  ).toThrow();
  expect(() =>
    readDefinition(definitionText({ ...q, player_ids: [23] })),
  ).toThrow();
});
