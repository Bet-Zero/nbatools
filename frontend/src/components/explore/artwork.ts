import { uniform } from "./uniform";
import { useSyncExternalStore } from "react";
import {
  normalizeIdentityId,
  normalizeTeamAbbreviation,
} from "../../lib/identity";

export type ArtKind = "portrait" | "thumbnail" | "mark" | "watermark";
type Index = Record<string, string>;
let index: Index | undefined, loading: Promise<void> | undefined;
function subscribe(update: () => void) {
  let active = true;
  if (!index) {
    loading ??= import("./artFiles").then(
      ({ files }) => {
        index = files;
      },
      () => {
        index = {};
      },
    );
    void loading.then(() => {
      if (active) update();
    });
  }
  return () => {
    active = false;
  };
}
const getIndex = () => index;
export function useArtwork() {
  return useSyncExternalStore(subscribe, getIndex);
}

export function sampleTeam(rows: { row: { team_abbrs?: string[] | null } }[]) {
  const code = rows[0]?.row.team_abbrs?.[0];
  return code &&
    rows.every(
      ({ row }) => row.team_abbrs?.length === 1 && row.team_abbrs[0] === code,
    )
    ? code
    : undefined;
}

/** Prefer the correct jersey, then an approved neutral cutout. Never guess
 * which team to use for a player with multiple teams in the selected games. */
export function assetKeys(
  kind: ArtKind,
  code?: string,
  person?: number | null,
) {
  const team = normalizeTeamAbbreviation(code),
    id = normalizeIdentityId(person);
  const teamKey = team ? ["teams/" + team] : [];
  if (kind === "mark" || kind === "watermark") return teamKey;
  const names = id ? (team ? [id + "-" + team, id] : [id]) : [];
  const portraits = names.map((name) => "players/" + name);
  if (kind === "portrait") return portraits;
  return [
    ...names.map((name) => "players/thumbs/" + name),
    ...portraits,
    ...teamKey,
  ];
}
export function candidates(files: Index | undefined, keys: string[]) {
  if (!files) return [];
  return keys.flatMap((key) =>
    ["webp", "png"].flatMap((ext) => {
      const path = "../../assets/" + key + "." + ext;
      return Object.hasOwn(files, path) ? [path] : [];
    }),
  );
}

/** Draw only a loaded local file from the build index, without another GET
 * or copying an arbitrary image URL into a downloadable SVG. */
export function exportArt(original: HTMLImageElement) {
  // The only inline picture allowed is a byte-for-byte match for our
  // locally generated fallback. Regenerate it from the bounded inputs.
  if (original.dataset.initials) {
    const safe = uniform(
      original.dataset.team,
      original.dataset.initials,
      original.dataset.alternate === "true",
    );
    return original.getAttribute("src") === safe &&
      (!original.currentSrc || original.currentSrc === safe)
      ? safe
      : undefined;
  }
  const path = original.dataset.localArt;
  if (
    !path ||
    !index ||
    !Object.hasOwn(index, path) ||
    original.getAttribute("src") !== index[path] ||
    (original.currentSrc && original.currentSrc !== original.src) ||
    new URL(original.src).origin !== location.origin ||
    !original.complete ||
    !original.naturalWidth ||
    !original.naturalHeight
  )
    return;
  const canvas = document.createElement("canvas");
  const scale = Math.min(
    1,
    1024 / Math.max(original.naturalWidth, original.naturalHeight),
  );
  canvas.width = Math.max(1, Math.round(original.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(original.naturalHeight * scale));
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  try {
    ctx.drawImage(original, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/png");
  } catch {
    return;
  }
}
