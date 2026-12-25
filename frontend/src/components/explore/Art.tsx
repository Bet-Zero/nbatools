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
  ...subject
}: Subject & {
  kind?: ArtKind;
  label?: string;
  fallback?: ReactNode;
  compact?: boolean;
}) {
  const index = useArtwork();
  const path = resolveArt(index, kind, subject)[0];
  const image = path && index?.get(path);
  const { team } = subject;
  if (image)
    return (
      <img
        key={image.url}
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
        data-art-match={artMatch(image, subject.season)}
        title={
          artMatch(image, subject.season) === "representative"
            ? `Representative ${image.club} artwork · ${image.season} collection`
            : undefined
        }
        loading={kind === "thumbnail" || kind === "mark" ? "lazy" : "eager"}
        decoding="async"
        onError={() => rejectArt(image.url)}
      />
    );
  if (fallback !== undefined) return fallback;
  if (compact) return null;
  const code = normalizeTeamAbbreviation(team);
  if (kind === "watermark")
    return code ? (
      <span className="teamLetters" aria-hidden="true">
        {code}
      </span>
    ) : null;
  return kind === "portrait" ? null : team || label ? (
    <span className="crest">{label || team}</span>
  ) : null;
}

export function HeroArt(subject: Subject) {
  return (
    <>
      <Art {...subject} kind="watermark" />
      {subject.person && <Art {...subject} kind="portrait" />}
    </>
  );
}
