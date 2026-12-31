import type { Subject } from "../../lib/artwork";
import Art, { HeroArt } from "./Art";
import { cardText } from "./cardText";
import "./boardHeadline.css";

type Reading = {
  value: string;
  unit: string;
  missing?: boolean;
  wide?: boolean;
  frequency?: boolean;
  makes?: string;
};

export function SupportingStats({ items }: { items?: string[] }) {
  if (!items?.length) return null;
  return (
    <p className="note supportingStats">
      {items.map((part, i) => (
        <span key={i}>{cardText(part)}</span>
      ))}
    </p>
  );
}

// Identity and spacing survive a change of evidence provider. The caller
// selects and formats the readings and supplies only verified club context.
export default function SingleHero({
  who,
  clubs,
  art,
  tag,
  condition,
  readings,
  basis,
}: {
  who: string;
  clubs?: string[] | null;
  art: Subject;
  tag?: string;
  condition?: string;
  readings: Reading[];
  basis?: string;
}) {
  const [first] = readings;
  return (
    <div className="hero boardHero singleHero">
      {!art.person && art.team && (
        <div className="matchArt singleClub" aria-hidden="true">
          <Art {...art} large />
        </div>
      )}
      <HeroArt {...art} name={who} />
      <div className="cardSubject">
        <div className="matchIdentity">
          <h2>
            {!!art.person && art.team && <Art {...art} label={art.team} />}
            {clubs?.length === 2 ? (
              <>
                <span>
                  <Art compact team={clubs[0]} season={art.season} />
                  {clubs[0]}
                </span>
                {" vs "}
                <span>
                  <Art compact team={clubs[1]} season={art.season} />
                  {clubs[1]}
                </span>
              </>
            ) : (
              who
            )}
          </h2>
        </div>
        {tag && <h4>{cardText(tag)}</h4>}
        {condition && (
          <small className="sampleCondition">{cardText(condition)}</small>
        )}
        {readings.length === 1 ? (
          <div className="heroValue">
            <strong
              data-rate={first.frequency || undefined}
              data-short={(first.wide && first.value.length <= 7) || undefined}
              className={
                first.missing
                  ? "wordValue"
                  : first.wide
                    ? "rangeValue"
                    : undefined
              }
            >
              {first.value}
            </strong>{" "}
            {first.unit && <span>{first.unit}</span>}
          </div>
        ) : (
          <div
            className="multi singleStats"
            data-size={readings.length}
            data-shots={readings.some((r) => r.makes) || undefined}
          >
            {readings.map(({ value, unit, makes }, i) => (
              <b key={unit + i}>
                <span>{value}</span> {unit}
                {makes && (
                  <>
                    {" "}
                    <small title="Made / attempted">{makes}</small>
                  </>
                )}
              </b>
            ))}
          </div>
        )}
        {basis && <small className="shotBasis">{cardText(basis)}</small>}
      </div>
    </div>
  );
}
