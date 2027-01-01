import { type ReactNode } from "react";
import {
  artMatch,
  resolveArt,
  rejectArt,
  useArtwork,
  type ArtKind,
  type Subject,
} from "../../lib/artwork";
import { normalizeTeamAbbreviation } from "../../lib/identity";
import { initials, uniform } from "./uniform";
import "./art.css";

const classes = {
  portrait: "portrait",
  thumbnail: "clubMark faceThumb",
  mark: "clubMark",
  watermark: "teamWatermark",
};
export default function Art({
  kind = "mark",
  label = "",
  fallback,
  compact,
  large,
  alternate = false,
  ...subject
}: Subject & {
  kind?: ArtKind;
  label?: string;
  fallback?: ReactNode;
  compact?: boolean;
  large?: boolean;
  alternate?: boolean;
}) {
  const index = useArtwork();
  // Use the full-size team mark already authorized for this card. A row
  // thumbnail is a fallback if its larger variant couldn't be loaded.
  const teamHero = large && kind === "mark";
  const path =
    (teamHero ? resolveArt(index, "watermark", subject)[0] : undefined) ??
    resolveArt(index, kind, subject)[0];
  const image = path && index?.get(path);
  const { team } = subject;
  const code = normalizeTeamAbbreviation(team) ?? undefined;
  const letters = kind === "portrait" ? initials(label) : "";
  const fallbackIdentity = letters
    ? {
        "data-initials": letters,
        "data-team": code,
        "data-alternate": alternate || undefined,
      }
    : kind === "mark"
      ? { "data-team": code }
      : {};
  if (image)
    return (
      <img
        key={image.url}
        {...fallbackIdentity}
        className={classes[kind]}
        alt={
          compact || kind === "portrait" || kind === "watermark"
            ? ""
            : label || team || ""
        }
        style={
          compact
            ? {
                width: 20,
                height: 20,
                verticalAlign: "middle",
                objectFit: kind === "thumbnail" ? "cover" : "contain",
              }
            : undefined
        }
        crossOrigin="anonymous"
        referrerPolicy="no-referrer"
        src={image.url}
        data-local-art={path}
        data-art-season={image.season}
        data-art-match={artMatch(image, subject.season, subject.since)}
        title={
          artMatch(image, subject.season, subject.since) === "representative"
            ? `Representative ${image.club} artwork · ${image.season} collection`
            : undefined
        }
        loading={
          kind === "thumbnail" || (kind === "mark" && !teamHero)
            ? "lazy"
            : "eager"
        }
        decoding="async"
        onError={() => rejectArt(image.url)}
      />
    );
  if (fallback !== undefined) return fallback;
  if (compact) return null;
  if (kind === "watermark") return null;
  if (kind === "portrait")
    return letters ? (
      <img
        alt=""
        className="uniform"
        {...fallbackIdentity}
        src={uniform(code, letters, alternate)}
      />
    ) : null;
  return team || label ? <span className="crest">{label || team}</span> : null;
}

export function HeroArt({
  name = "",
  alternate = false,
  ...subject
}: Subject & { name?: string; alternate?: boolean }) {
  return (
    <>
      <Art {...subject} kind="watermark" />
      {subject.person && (
        <Art {...subject} kind="portrait" label={name} alternate={alternate} />
      )}
    </>
  );
}

// In a list each team needs its own mark in the same space a player
// uses for a portrait. Only a player has a watermark behind that art.
export function MatchArt({
  art,
  name,
  large,
  alternate,
}: {
  art: Subject;
  name: string;
  large?: boolean;
  alternate?: boolean;
}) {
  return (
    <div className="matchArt" aria-hidden="true">
      {art.person ? (
        <HeroArt {...art} name={name} alternate={alternate} />
      ) : (
        <Art {...art} large={large} />
      )}
    </div>
  );
}
