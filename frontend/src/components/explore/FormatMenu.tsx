import { useContext, useState } from "react";
import { Settings, cards } from "../../hooks/preferences";
import { families } from "./split";
type StyleProps = {
  card: string;
  style: (s: string) => void;
  canCompare: boolean;
};
export function StyleChoices({ card, style, canCompare }: StyleProps) {
  const { prefs, update } = useContext(Settings);
  const [prior, undo] = useState("");
  return (
    <>
      <h3>Answer style</h3>
      {cards.map((k) => (
        <button
          key={k}
          aria-pressed={card === k}
          disabled={k === "Comparison" && !canCompare}
          onClick={() => {
            undo(card);
            style(k);
          }}
        >
          {k}
        </button>
      ))}
      {prior && (
        <button
          onClick={() => {
            style(prior);
            undo("");
          }}
        >
          Undo style
        </button>
      )}
      <button
        disabled={prefs.card === card || (card === "Comparison" && !canCompare)}
        onClick={() => update({ card })}
      >
        Make default
      </button>
      {!canCompare && (
        <p className="note">
          Comparison needs related samples with comparable values.{" "}
          {card === "Comparison" &&
            "Classic is shown for this answer. Your default is unchanged."}
        </p>
      )}
    </>
  );
}
export default function FormatMenu({
  family,
  select,
  mine,
  ...choice
}: StyleProps & {
  family: string;
  select: (s: string) => void;
  mine: () => void;
}) {
  return (
    <>
      <StyleChoices {...choice} />
      <h3>Table columns</h3>
      {Object.keys(families).map((k) => (
        <button key={k} aria-pressed={family === k} onClick={() => select(k)}>
          {k}
        </button>
      ))}
      <button onClick={mine} aria-pressed={family === "Mine"}>
        Mine
      </button>
    </>
  );
}
