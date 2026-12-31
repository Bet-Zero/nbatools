import { expect, it } from "vitest";
import { newRequest } from "../lib/search";
import { changedStat, statLabel } from "./searchProgress";
it("shows the actual changed units while waiting or retrying, never a per-game label for a game count", () => {
  const points = {
    ...newRequest(),
    metric: "pts" as const,
    calculation: "total" as const,
  };
  const assists = {
    ...points,
    metric: "ast" as const,
    calculation: "average" as const,
  };
  expect(statLabel(points)).toBe("Total PTS");
  expect(changedStat({ request: assists }, points)).toBe("APG");
  expect(changedStat({ request: assists }, assists)).toBeUndefined();
  expect(changedStat({ request: assists, drill: 0 }, points)).toBeUndefined();
  expect(statLabel({ ...assists, calculation: "count" })).toBeUndefined();
  expect(statLabel({ ...assists, sequence: "longest" })).toBeUndefined();
});
