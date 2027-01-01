import type { ReactNode } from "react";

// A preview owns no sort or rank. Its caller chooses proven rows, labels,
// sample units and any caveat before handing it a short display list.
export default function GroupPreview({
  caption,
  heading,
  detail,
  rows,
  note,
}: {
  caption?: string;
  heading: string;
  detail?: string;
  rows: {
    name: ReactNode;
    tied?: boolean;
    value?: ReactNode;
    games?: number | string | null;
  }[];
  note?: string;
}) {
  return (
    <div className="peerLeaders">
      {caption && <h4>{caption}</h4>}
      <h2>{heading}</h2>
      {detail && <small>{detail}</small>}
      {rows.map(({ name, tied, value, games }, i) => (
        <div key={i}>
          <span>
            {name}
            {tied && " · Tied"}
          </span>
          {value != null && <b>{value}</b>}
          {games != null && <small>{games} GP</small>}
        </div>
      ))}
      {note && <small>{note}</small>}
    </div>
  );
}
