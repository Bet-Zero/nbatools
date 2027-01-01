import type { Subject } from "../../lib/artwork";
import type { StudyStory } from "./studyStory";
import { metricLabels, type Metric } from "../../api/search";
import { clubName, shootingPhrase } from "./gameScope";
import { cardText } from "./cardText";
import { sampleCount } from "./split";
import { featured } from "./presentation";
import SingleHero from "./SingleHero";

import { windowScope } from "./studyWindow";
type Sample = NonNullable<StudyStory["gameSample"]>;
const shot: Record<string, string> = {
  "FG%": "from the field",
  "3P%": "from three",
  "FT%": "from the line",
};

export function FrequencyLine({
  who,
  story,
  rate,
  art,
  style,
  stage,
}: {
  who: string;
  story: StudyStory;
  rate: Pick<
    NonNullable<Sample["frequency"]>,
    "lead" | "timing" | "countOnly"
  > & { rate: number | null; variable?: boolean; provisional?: boolean };
  art: Subject;
  style: string;
  stage: Sample["stage"];
}) {
  const season =
    stage.season.replace("-", "–") + " " + stage.season_type.toLowerCase();
  return (
    <>
      <SingleHero
        who={who}
        art={art}
        tag={
          rate.provisional ? story.heading + " · Possible range" : story.heading
        }
        readings={[
          {
            value: story.value!,
            wide: rate.variable,
            frequency: style === "Classic",
            unit: style === "Classic" || rate.countOnly ? story.unit : "",
          },
        ]}
        basis={style === "Classic" || rate.countOnly ? undefined : story.sample}
      />
      {style === "Classic" && !rate.countOnly ? (
        <p className="matchSummary">
          {cardText(rate.lead)} <b>{cardText(story.sample!)}</b>{" "}
          {cardText(rate.timing)}
        </p>
      ) : (
        <>
          {style === "Comparison" && rate.rate != null && !rate.variable && (
            <div className="differences" aria-hidden="true">
              <span className="barTrack">
                <span style={{ width: rate.rate * 100 + "%" }} />
              </span>
            </div>
          )}
          <p className="matchScope">{cardText(season)}</p>
        </>
      )}
    </>
  );
}
export default function StudyLine({
  who,
  story,
  sample,
  style,
  art,
}: {
  who: string;
  story: StudyStory;
  sample: Sample;
  style: string;
  art: Subject;
}) {
  const { stage: s, dates, games, attempts, crossing } = sample;
  const season = s.season.replace("-", "–") + " " + s.season_type.toLowerCase();
  if (story.milestone)
    return (
      <>
        <SingleHero
          who={who}
          art={art}
          tag={story.heading}
          readings={[
            {
              value: story.value!,
              unit: story.unit,
              wide: /^\d{4}$/.test(story.unit),
            },
          ]}
        />
        {style === "Classic" ? (
          <p className="matchSummary">{cardText(story.sentence)}</p>
        ) : (
          <p className="matchScope">
            {cardText(
              "Reached " +
                story.milestone +
                " in " +
                sampleCount(games, "games") +
                " · " +
                season,
            )}
          </p>
        )}
      </>
    );
  if (sample.frequency)
    return (
      <FrequencyLine
        who={who}
        story={story}
        rate={sample.frequency}
        art={art}
        style={style}
        stage={s}
      />
    );
  const phrasing = windowScope(sample);
  const subject =
    s.subject === "team" ? clubName(who).replace(/^the /, "The ") : who;
  const units = story.unit;
  const value = story.value ?? "";
  const scope = phrasing ?? sampleCount(games, "qualifying games");
  const line = story.line ?? [{ unit: story.unit, value: story.value ?? "" }];
  const multi = line.length > 1;
  const field = s.measures[0];
  const metric = field.replace(/^(total|avg)_/, "") as Metric;
  const isRate = !!shot[units];
  const record = units === "W–L";
  const average = !s.compute?.length && field.startsWith("avg_");
  const total = !s.compute?.length && field.startsWith("total_");
  const perMinute = s.compute?.find((f) => f.op === "per_minute");
  const basis =
    perMinute && typeof perMinute.args?.[0] === "string"
      ? metricLabels[perMinute.args[0].replace(/^total_/, "") as Metric]
      : undefined;
  const scaled =
    perMinute &&
    s.compute
      ?.find((f) => f.op === "product" && f.args?.includes(perMinute.id))
      ?.args?.find((x) => typeof x === "number");
  const stat =
    basis && scaled
      ? basis.toLowerCase() + " per " + scaled + " minutes"
      : (total || average) && metricLabels[metric]
        ? metricLabels[metric].toLowerCase()
        : units;
  const windowLine =
    multi &&
    phrasing?.startsWith(s.subject === "team" ? "their " : "his ") &&
    dates;
  const action =
    !s.compute?.length &&
    !multi &&
    shootingPhrase(
      metric,
      value,
      average ? "average" : total ? "total" : "rate",
    );
  const verb = action
    ? action.verb
    : multi
      ? windowLine
        ? " played "
        : " played in "
      : isRate
        ? " shot "
        : record
          ? " went "
          : average || scaled
            ? " averaged "
            : total
              ? " totaled "
              : " recorded ";
  const inSample = multi ? "" : (isRate ? " " + shot[units] : "") + " in ";
  const end = crossing
    ? " " + crossing.phrase + "."
    : " " +
      (scope.startsWith("his ") || scope.startsWith("their ")
        ? "of"
        : "during") +
      " the " +
      season +
      (windowLine ? " from " + dates?.replace(/\s*–\s*/, " to ") : "") +
      ".";
  const figure = action
    ? action.figure
    : multi
      ? scope
      : value + (isRate || record ? "" : " " + stat);
  const tag = crossing && style === "Classic" ? season : story.heading;
  return (
    <>
      <SingleHero
        who={who}
        art={art}
        tag={tag}
        readings={featured(line, false, style === "Minimal")}
        basis={attempts}
      />
      {style === "Classic" ? (
        <p className="matchSummary">
          {subject}
          {verb}
          <b>{cardText(figure)}</b>
          {cardText(inSample + (multi ? "" : scope) + end)}
        </p>
      ) : (
        <p className="matchScope">
          {cardText([sampleCount(games, "games"), season].join(" · "))}
        </p>
      )}
      {story.conditions && <p className="note">{cardText(story.conditions)}</p>}
      {crossing && style !== "Classic" && (
        <p className="note">{cardText(crossing.detail)}</p>
      )}
      {!crossing && story.sentence && (
        <p className="note">
          {sample.pool && style !== "Context"
            ? sample.pool.short
            : story.sentence}
        </p>
      )}
      {(!windowLine || style !== "Classic") &&
        (s.window || style === "Context") &&
        dates && <p className="note">{dates}</p>}
      {style === "Context" && story.detail && (
        <p className="note">{story.detail}</p>
      )}
    </>
  );
}
