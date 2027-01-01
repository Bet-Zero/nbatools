import teamColorsJson from "../styles/team-colors.json";

type IdentityId = number | string | null | undefined;

export interface TeamColors {
  primary: string;
  secondary: string;
}

export type TeamColorVars = {
  "--team-primary": string;
  "--team-secondary": string;
};

const TEAM_COLORS: Record<string, TeamColors> = teamColorsJson;

function normalizeOptionalText(
  value: string | null | undefined,
): string | null {
  const trimmed = value?.trim();
  return trimmed ? trimmed : null;
}

export function normalizeIdentityId(value: IdentityId): string | null {
  if (value === null || value === undefined) return null;
  if (typeof value === "number") {
    return Number.isSafeInteger(value) && value > 0 ? String(value) : null;
  }

  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) return null;

  const asNumber = Number(trimmed);
  return Number.isSafeInteger(asNumber) && asNumber > 0 ? trimmed : null;
}

export function normalizeTeamAbbreviation(
  value: string | null | undefined,
): string | null {
  const normalized = normalizeOptionalText(value)?.toUpperCase() ?? null;
  if (!normalized) return null;
  return /^[A-Z]{2,4}$/.test(normalized) ? normalized : null;
}

export function getTeamColors(
  teamAbbr: string | null | undefined,
): TeamColors | null {
  const normalizedAbbr = normalizeTeamAbbreviation(teamAbbr);
  return normalizedAbbr ? (TEAM_COLORS[normalizedAbbr] ?? null) : null;
}

export function getTeamColorVars(
  teamAbbr: string | null | undefined,
): TeamColorVars | null {
  const colors = getTeamColors(teamAbbr);
  return colors
    ? {
        "--team-primary": colors.primary,
        "--team-secondary": colors.secondary,
      }
    : null;
}
