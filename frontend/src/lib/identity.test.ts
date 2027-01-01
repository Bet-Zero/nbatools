import { describe, expect, it } from "vitest";
import {
  getTeamColorVars,
  getTeamColors,
  normalizeIdentityId,
  normalizeTeamAbbreviation,
} from "./identity";

describe("identity helpers", () => {
  it("normalizes stable numeric ids", () => {
    expect(normalizeIdentityId(203999)).toBe("203999");
    expect(normalizeIdentityId(" 1610612747 ")).toBe("1610612747");
    expect(normalizeIdentityId(0)).toBeNull();
    expect(normalizeIdentityId(-1)).toBeNull();
    expect(normalizeIdentityId("abc")).toBeNull();
    expect(normalizeIdentityId(null)).toBeNull();
  });

  it("normalizes team abbreviations without accepting arbitrary labels", () => {
    expect(normalizeTeamAbbreviation(" lal ")).toBe("LAL");
    expect(normalizeTeamAbbreviation("NYK")).toBe("NYK");
    expect(normalizeTeamAbbreviation("Lakers")).toBeNull();
    expect(normalizeTeamAbbreviation("")).toBeNull();
  });

  it("looks up team colors from the team color map", () => {
    expect(getTeamColors("lal")).toEqual({
      primary: "#552583",
      secondary: "#FDB927",
    });
    expect(getTeamColors("unknown")).toBeNull();
    expect(getTeamColors(null)).toBeNull();
  });

  it("returns scoped team CSS variable values", () => {
    expect(getTeamColorVars("BOS")).toEqual({
      "--team-primary": "#007A33",
      "--team-secondary": "#BA9653",
    });
    expect(getTeamColorVars("SEA")).toBeNull();
  });
});
