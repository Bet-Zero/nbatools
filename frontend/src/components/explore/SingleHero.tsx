import type { Subject } from "../../lib/artwork";
import Art, { HeroArt } from "./Art";
import { cardText } from "./cardText";
import "./boardHeadline.css";

type Reading = {
  value: string;
  unit: string;
  missing?: boolean;
  interval?: boolean;
  frequency?: boolean;
};

// Identity and spacing survive a change of evidence provider. The caller
// selects and formats the readings and supplies only verified club context.
export default function SingleHero({
  who,
  art,
  tag,
  readings,
  basis,
}: {
  who: string;
  art: Subject;
  tag?: string;
  readings: Reading[];
  basis?: string;
}) {
  const [first] = readings;
  return (
    <div className="hero boardHero singleHero">
      {!art.person && art.team && (
        <div className="matchArt singleClub" aria-hidden="true">
          <Art {...art} />
        </div>
      )}
      <HeroArt {...art} name={who} />
      <div className="cardSubject">
        <div className="matchIdentity">
          <h2>
            {art.team && (
              <Art
                {...art}
                label={art.team}
                fallback={art.person ? undefined : null}
              />
            )}
            {who}
          </h2>
        </div>
        {tag && <h4>{cardText(tag)}</h4>}
        {readings.length === 1 ? (
          <div className="heroValue">
            <strong
              data-rate={first.frequency || undefined}
              className={
                first.missing
                  ? "wordValue"
                  : first.interval
                    ? "rangeValue"
                    : undefined
              }
            >
              {first.value}
            </strong>{" "}
            {first.unit && <span>{first.unit}</span>}
          </div>
        ) : (
          <div className="multi singleStats" data-size={readings.length}>
            {readings.map(({ value, unit }, i) => (
              <b key={unit + i}>
                <span>{value}</span> {unit}
              </b>
            ))}
          </div>
        )}
        {basis && <small className="shotBasis">{cardText(basis)}</small>}
      </div>
    </div>
  );
}
