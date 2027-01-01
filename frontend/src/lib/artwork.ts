import { useSyncExternalStore } from "react";
import { normalizeIdentityId, normalizeTeamAbbreviation } from "./identity";
import { inLatestEra, sameEra, seasonStart } from "./artworkEras";

export type ArtKind = "portrait" | "thumbnail" | "mark" | "watermark";
export type Subject = {
  team?: string;
  teamId?: number | null;
  person?: number | null;
  season?: string;
  /** First observed season when the portrait represents a span. */
  since?: string;
};
export type Picture = {
  url: string;
  share: boolean;
  club: string;
  team: number;
  season: string;
};

// Keep only actual source keys. A failed URL can disappear from the map
// without changing the list of seasons to try for that identity.
export class Index extends Map<string, Picture> {
  readonly seasons: Map<string, string[]>;

  constructor(previous?: Index) {
    super(previous);
    this.seasons = previous?.seasons ?? new Map();
  }
}

export function artMatch(image: Picture, target?: string, since?: string) {
  if (since && since !== target) return "representative";
  if (image.season === "*") return "timeless";
  return image.season === target ? "exact" : "representative";
}

type Sample = { season: string; end_season?: string | null };

export function artSeason(q: Sample, gameSeason?: string | number | null) {
  if (
    typeof gameSeason === "string" &&
    /^(?:19|20)\d{2}-\d{2}$/.test(gameSeason)
  )
    return gameSeason;
  return !q.end_season || q.end_season === q.season ? q.season : undefined;
}

const configured = import.meta.env.VITE_ARTWORK;
const local = /^http:\/\/(localhost|127\.0\.0\.1):\d{1,5}$/;
const simulator =
  import.meta.env.DEV && local.test(configured) ? configured : "";
export const hosted = configured === "1" || !!simulator;

function safeURL(value: unknown, devOrigin: string) {
  if (typeof value !== "string" || value.length > 1500) return false;
  const url = new URL(value);
  return (
    !url.username &&
    !url.password &&
    !url.hash &&
    /^\/nbatools-artwork\/v1\/images\/[a-f0-9]{64}\.webp$/.test(url.pathname) &&
    (/^https:\/\/[a-f0-9]{32}\.r2\.cloudflarestorage\.com$/.test(url.origin) ||
      (local.test(devOrigin) && url.origin === devOrigin))
  );
}

export function parseIndex(data: unknown, devOrigin = ""): Index {
  const index = new Index();
  const { version, assets } = data as {
    version: number;
    assets: Record<string, unknown>[];
  };
  if (version !== 1 || !Array.isArray(assets) || assets.length > 3000)
    throw Error("Invalid artwork version");
  const clubs = new Map<string, number>();
  for (const {
    player,
    team,
    club,
    season,
    card,
    thumb,
    export: share,
    display,
  } of assets) {
    if (
      typeof player !== "number" ||
      typeof team !== "number" ||
      !(player || team) ||
      (player !== 0 && !normalizeIdentityId(player)) ||
      (team !== 0 && !normalizeIdentityId(team)) ||
      typeof club !== "string" ||
      (team ? normalizeTeamAbbreviation(club) !== club : club !== "") ||
      typeof season !== "string" ||
      (season !== "*" && seasonStart(season) === undefined) ||
      (display !== undefined && display !== true) ||
      typeof share !== "boolean" ||
      !safeURL(card, devOrigin) ||
      !safeURL(thumb, devOrigin)
    )
      throw Error("Invalid artwork entry");
    const alias = club + "/" + season;
    if (clubs.has(alias) && clubs.get(alias) !== team)
      throw Error("Ambiguous artwork club");
    clubs.set(alias, team);
    for (const code of new Set([club, String(team)])) {
      if (team && season !== "*") {
        const id = player + "/" + code;
        const list = index.seasons.get(id) ?? [];
        list.push(season);
        index.seasons.set(id, list);
      }
      for (const [size, url] of [
        ["card", card],
        ["thumb", thumb],
      ] as const) {
        const key = [player, code, season, size].join("/");
        if (index.has(key)) throw Error("Ambiguous artwork");
        index.set(key, { url: url as string, share, club, team, season });
      }
    }
  }
  return index;
}

// Order only existing source keys for this player and observed team. A
// player's sole photo (or their current roster) is never team evidence.
function representativeKeys(
  index: Index,
  identity: string,
  size: string,
  year: number,
  kind: "portrait" | "mark",
) {
  const candidates: { key: string; start: number }[] = [];
  for (const season of index.seasons.get(identity) ?? []) {
    const start = seasonStart(season);
    if (!start || start === year) continue;
    const key = [identity, season, size].join("/");
    const image = index.get(key);
    if (image && sameEra(image.team, image.club, start, year, kind))
      candidates.push({ key, start });
  }
  return candidates
    .sort(
      (a, b) =>
        Math.abs(a.start - year) - Math.abs(b.start - year) ||
        a.start - b.start,
    )
    .map(({ key }) => key);
}

export function resolveArt(
  index: Index | undefined,
  kind: ArtKind,
  subject: Subject,
) {
  if (!index) return [];
  const player = normalizeIdentityId(subject.person);
  const code = normalizeTeamAbbreviation(subject.team);
  const teamId = normalizeIdentityId(subject.teamId);
  const team =
    (subject.team != null && !code) || (subject.teamId != null && !teamId)
      ? null
      : teamId || code;
  const season = subject.season;
  const year = season && seasonStart(season);
  const since = subject.since && seasonStart(subject.since);
  if (subject.since && (!year || !since || since > year)) return [];
  const keys: string[] = [];
  const add = (id: string, size: "card" | "thumb") => {
    const identity = id + "/" + team;
    const role = id === "0" ? "mark" : "portrait";
    if (year) {
      if (team) keys.push([identity, season, size].join("/"));
      if (role === "portrait") keys.push([id, "", season, size].join("/"));
      if (team)
        keys.push(...representativeKeys(index, identity, size, year, role));
    }
    if (team) {
      // Even explicitly timeless art cannot change a franchise's identity.
      const timeless = identity + "/*/" + size;
      const image = index.get(timeless);
      if (
        image &&
        (year ? inLatestEra(image.club, year, role) : !season && code)
      )
        keys.push(timeless);
    }
    if (role === "portrait") keys.push(id + "//*/" + size);
  };
  if (player && (kind === "portrait" || kind === "thumbnail"))
    add(player, kind === "thumbnail" ? "thumb" : "card");
  if (team && kind !== "portrait")
    add("0", kind === "watermark" ? "card" : "thumb");
  return keys.filter((k) => {
    const file = index.get(k);
    if (!file || (file.club && code && code !== file.club)) return false;
    if (year && since && since !== year) {
      const role = k.startsWith("0/") ? "mark" : "portrait";
      if (!file.club || !sameEra(file.team, file.club, since, year, role))
        return false;
    }
    return true;
  });
}

let index: Index | undefined = hosted ? undefined : new Index();
let loading: Promise<void> | undefined;
let refresh: number | undefined;
const listeners = new Set<() => void>();

async function fetchIndex() {
  if (!hosted) return new Index();
  const result = await fetch(simulator + "/api/artwork", {
    signal: AbortSignal.timeout(4500),
    redirect: "error",
    credentials: "same-origin",
  });
  if (!result.ok || Number(result.headers.get("content-length")) > 4000000)
    throw Error("Artwork unavailable");
  return parseIndex(await result.json(), simulator);
}

let expires = 0;
let retryMinutes = 1;
function schedule() {
  clearTimeout(refresh);
  if (hosted && listeners.size && !loading && !document.hidden)
    refresh = window.setTimeout(load, Math.max(0, expires - Date.now()));
}
function load() {
  if (loading) return loading;
  loading = fetchIndex()
    .then((result) => {
      index = result;
      retryMinutes = 1;
      expires = Date.now() + 15 * 60000;
    })
    .catch(() => {
      // Do not keep revoked permissions after a failed refresh.
      index = new Index();
      expires = Date.now() + retryMinutes * 60000;
      retryMinutes = Math.min(15, retryMinutes * 2);
    })
    .finally(() => {
      loading = undefined;
      for (const listener of listeners) listener();
      schedule();
    });
  return loading;
}
function subscribe(update: () => void) {
  if (hosted && !listeners.size)
    document.addEventListener("visibilitychange", schedule);
  listeners.add(update);
  if (!index || (hosted && Date.now() >= expires)) void load();
  else schedule();
  return () => {
    listeners.delete(update);
    if (!listeners.size) {
      clearTimeout(refresh);
      document.removeEventListener("visibilitychange", schedule);
    }
  };
}
// One negative cache per manifest, shared by cards, rows and exports. A new
// manifest (including a renewed signature) makes failed objects eligible again.
export function rejectArt(url: string) {
  if (!index) return;
  const next = new Index(index);
  for (const [key, picture] of next) if (picture.url === url) next.delete(key);
  if (next.size === index.size) return;
  index = next;
  for (const listener of listeners) listener();
}

const current = () => index;
export function useArtwork() {
  return useSyncExternalStore(subscribe, current);
}
export async function readyArt() {
  if (!index || loading || (hosted && Date.now() >= expires)) await load();
  return index;
}

/** Only serialize the exact approved, decoded DOM image. No export-time GET. */
export function exportArt(original: HTMLImageElement) {
  const path = original.dataset.localArt;
  const picture = path && index?.get(path);
  if (
    !picture ||
    !picture.share ||
    (original.dataset.artMatch !== "exact" &&
      original.dataset.artMatch !== "timeless") ||
    original.getAttribute("src") !== picture.url ||
    (original.currentSrc && original.currentSrc !== original.src) ||
    (new URL(original.src).origin !== location.origin &&
      original.crossOrigin !== "anonymous") ||
    !original.complete ||
    !original.naturalWidth ||
    !original.naturalHeight
  )
    return;
  const canvas = document.createElement("canvas");
  canvas.width = original.naturalWidth;
  canvas.height = original.naturalHeight;
  if (Math.max(canvas.width, canvas.height) > 1040) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  try {
    ctx.drawImage(original, 0, 0);
    return canvas.toDataURL("image/png");
  } catch {
    return;
  }
}
