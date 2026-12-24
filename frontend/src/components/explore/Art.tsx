import { useState } from "react";

// Only approved, bundled raster assets. Missing or undecodable art has a
// stable text fallback. Never request an external image from a search.
const files = import.meta.glob<string>(
  "../../assets/{players,teams}/*.{webp,png}",
  { eager: true, query: "?inline", import: "default" },
);
export default function Art({
  team,
  person,
  portrait = false,
  thumbnail = false,
  label = "",
}: {
  team?: string;
  person?: number | null;
  portrait?: boolean;
  thumbnail?: boolean;
  label?: string;
}) {
  const id = portrait || thumbnail ? "players/" + person : "teams/" + team;
  const prefix = "../../assets/" + id;
  const src = files[prefix + ".webp"] || files[prefix + ".png"];
  const [failed, disable] = useState("");
  if (src && failed !== src)
    return (
      <img
        className={portrait ? "portrait" : "clubMark"}
        alt={portrait ? "" : label || team}
        src={src}
        onError={() => disable(src)}
      />
    );
  return portrait ? null : team || label ? (
    <span className="crest">{label || team}</span>
  ) : null;
}
