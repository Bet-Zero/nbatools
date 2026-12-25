import { useState } from "react";
import { assetKeys, candidates, useArtwork, type ArtKind } from "./artwork";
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
  team,
  person,
  kind = "mark",
  label = "",
  alternate = false,
}: {
  team?: string;
  person?: number | null;
  kind?: ArtKind;
  label?: string;
  alternate?: boolean;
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
  if (kind === "watermark") return null;
  if (kind === "portrait") {
    const letters = initials(label);
    return letters ? (
      <img
        alt=""
        className="uniform"
        data-initials={letters}
        data-team={code ?? undefined}
        data-alternate={alternate || undefined}
        src={uniform(code ?? undefined, letters, alternate)}
      />
    ) : null;
  }
  return team || label ? <span className="crest">{label || team}</span> : null;
}

export function HeroArt({
  team,
  person,
  name = "",
  alternate = false,
}: {
  team?: string;
  person?: number | null;
  name?: string;
  alternate?: boolean;
}) {
  return (
    <>
      <Art team={team} kind="watermark" />
      {person && (
        <Art
          team={team}
          person={person}
          label={name}
          kind="portrait"
          alternate={alternate}
        />
      )}
    </>
  );
}
