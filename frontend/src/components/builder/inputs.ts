import { directoryRevision, onDirectoryReset } from "../../api/dataRevision";
import { useEffect, useState, useSyncExternalStore } from "react";
import { cachedIdentities, seasonIdentities } from "../../api/client";
import type {
  GameRequest,
  Identities,
  Identity,
  Condition,
  Step,
  PlayerCondition,
} from "../../api/search";

export function useIdentities(
  scope: Pick<GameRequest, "season" | "season_type"> | undefined,
  enabled: boolean | "cached" = true,
  generation?: string,
) {
  const { season, season_type } = scope ?? {};
  const [loaded, setLoaded] = useState<{
    key: string;
    data: Identities | null;
  }>();
  const [attempt, setAttempt] = useState(0);
  const revision = useSyncExternalStore(onDirectoryReset, directoryRevision);
  const key = JSON.stringify([
    season,
    season_type,
    generation,
    attempt,
    revision,
  ]);
  useEffect(() => {
    if (!enabled || !season || !season_type) return;
    let active = true;
    const directory =
      enabled === "cached"
        ? cachedIdentities(season, season_type)
        : seasonIdentities(season, season_type);
    directory?.then(
      (data) => {
        if (active)
          setLoaded({
            key,
            data: generation && generation !== data.generation ? null : data,
          });
      },
      () => {
        if (active) setLoaded({ key, data: null });
      },
    );
    return () => {
      active = false;
    };
  }, [key, season, season_type, enabled, generation]);
  return {
    names: loaded?.key === key ? loaded.data : undefined,
    retry: () => setAttempt((number) => number + 1),
  };
}

export function normalize(name: string) {
  return name
    .normalize("NFD")
    .replace(/\p{Mark}/gu, "")
    .toLowerCase()
    .trim();
}

export function identify(
  text: string,
  names: Identity[] = [],
): number[] | null {
  if (!text.trim()) return null;
  return text.split(",").map((item) => {
    const part = normalize(item);
    if (/^\d+$/.test(part)) return Number(part);
    const matches = names.filter(
      (person) =>
        normalize(person.name) === part ||
        (person.abbr && normalize(person.abbr) === part),
    );
    return matches.length === 1 ? matches[0].id : 0;
  });
}

export type Comparison = "min" | "max" | "equal" | "range" | "over" | "under";
export type Draft = Step & { comparison?: Comparison; text?: string };

export function needsNames(value: string | Draft): boolean {
  if (typeof value === "string") return /[^0-9,\s]/.test(value);
  if ("op" in value) return value.conditions.some(needsNames);
  return value.text != null && needsNames(value.text);
}

// Make the comparison explicit before sending it. Draft-only labels and name
// fragments never enter the structured request.
export function resolveStep(draft: Draft, names?: Identities | null): Step {
  const { comparison, text, ...step } = draft;
  if ("op" in step)
    return {
      ...step,
      conditions: step.conditions.map(
        (child) => resolveStep(child, names) as Condition,
      ),
    };
  if ("ids" in step)
    return {
      ...step,
      ids: text === undefined ? step.ids : (identify(text, names?.teams) ?? []),
    };
  if ("player_id" in step) {
    const ids =
      text === undefined ? [step.player_id] : identify(text, names?.players);
    return {
      ...step,
      player_id: ids?.length === 1 ? ids[0] : 0,
      conditions: step.conditions?.map(
        (item) => resolveStep(item, names) as PlayerCondition,
      ),
    };
  }
  if (!("stat" in step) || !comparison) return step;
  const { min_value, max_value, ...fields } = step;
  const value = min_value ?? max_value;
  if (comparison === "equal")
    return { ...fields, min_value: value, max_value: value };
  if (comparison === "over")
    return { ...fields, min_value: value, strict_min: true };
  if (comparison === "under")
    return { ...fields, max_value: value, strict_max: true };
  if (comparison === "min") return { ...fields, min_value: value };
  if (comparison === "max") return { ...fields, max_value: value };
  return { ...fields, min_value, max_value };
}
