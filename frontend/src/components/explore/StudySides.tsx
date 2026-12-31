import { Fragment } from "react";
import type { StudySide } from "./studyStory";
import { cardText } from "./cardText";
import { HeroArt } from "./Art";
import "./boardHeadline.css";
export default function StudySides({
  pair,
  style,
  heading,
  season,
}: {
  season?: string;
  pair: [StudySide, StudySide];
  style: string;
  heading: string;
}) {
  const max = Math.max(...pair.map((s) => s.n));
  const bars =
    style === "Comparison" &&
    max > 0 &&
    pair[0].unit === pair[1].unit &&
    pair.every((s) => s.n >= 0);
  const bar = (n: number) =>
    bars && (
      <span className="barTrack" aria-hidden="true">
        <span style={{ width: (100 * n) / max + "%" }} />
      </span>
    );
  return (
    <>
      {heading && <p className="matchSummary">{cardText(heading)}</p>}
      <div className="hero boardHero paired studyPair">
        {pair.map((side, i) => (
          <div key={i} className="cardSubject">
            {!!side.player && (
              <div className="matchArt">
                <HeroArt
                  person={side.player}
                  name={side.label}
                  season={season}
                />
              </div>
            )}
            <h2>{side.label}</h2>
            {side.count && <small>{cardText(side.count)}</small>}
            {side.line && style !== "Minimal" ? (
              <div className="multi singleStats">
                {side.line.map(({ value, unit }, j) => (
                  <Fragment key={unit}>
                    <b>
                      <span>{value}</span> {unit}
                    </b>
                    {!j && bar(side.n)}
                  </Fragment>
                ))}
              </div>
            ) : (
              <div className="heroValue">
                <strong>{side.value}</strong> <span>{side.unit}</span>
              </div>
            )}
            {!side.line && bar(side.n)}
            {style === "Context" && side.detail && (
              <small>{cardText(side.detail)}</small>
            )}
          </div>
        ))}
      </div>
    </>
  );
}
