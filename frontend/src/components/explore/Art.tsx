import { useState } from "react";
import { assetKeys, candidates, useArtwork, type ArtKind } from "./artwork";
import { normalizeTeamAbbreviation } from "../../lib/identity";
import "./art.css";

const classes = {
  portrait: "portrait",
  thumbnail: "clubMark faceThumb",
  mark: "clubMark",
  watermark: "teamWatermark",
};
export default function Art({
  team,
  person,
  kind = "mark",
  label = "",
}: {
  team?: string;
  person?: number | null;
  kind?: ArtKind;
  label?: string;
}) {
  const files = useArtwork();
  const [failed, disable] = useState<string[]>([]);
  const code = normalizeTeamAbbreviation(team);
  const path = candidates(files, assetKeys(kind, team, person)).find(
    (path) => !failed.includes(path),
  );
  if (files && path)
    return (
      <img
        className={classes[kind]}
        alt={
          kind === "portrait" || kind === "watermark" ? "" : label || team || ""
        }
        src={files[path]}
        data-local-art={path}
        loading={kind === "thumbnail" || kind === "mark" ? "lazy" : "eager"}
        decoding="async"
        onError={() => disable((errors) => [...errors, path])}
      />
    );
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

export function HeroArt({
  team,
  person,
}: {
  team?: string;
  person?: number | null;
}) {
  return (
    <>
      <Art team={team} kind="watermark" />
      {person && <Art person={person} team={team} kind="portrait" />}
    </>
  );
}
