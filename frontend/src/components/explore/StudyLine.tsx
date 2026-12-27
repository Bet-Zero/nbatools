import type { Subject } from "../../lib/artwork";
import type { StudyStory } from "./studyStory";
import { metricLabels, type Metric } from "../../api/search";
import { clubName, sampleParts, shootingPhrase } from "./gameScope";
import { cardText } from "./cardText";
import { sampleCount } from "./split";
import { featured } from "./presentation";
import SingleHero from "./SingleHero";

type Sample = NonNullable<StudyStory["gameSample"]>;
function windowScope({ stage: s, games, pool, slots }: Sample) {
  const team = s.subject === "team",
    w = s.window;
  const before = sampleParts(s.steps ?? [], {});
  const after = sampleParts(w?.after ?? [], {});
  if (
    !before ||
    !after ||
    w?.reset === "career" ||
    w?.clock === "calendar" ||
    w?.clock === "team"
  )
    return;
  const common = [before.suffix, pool && "against the " + pool]
    .filter(Boolean)
    .join(" ");
  if (!w)
    return [sampleCount(games, before.noun), common].filter(Boolean).join(" ");
  if (!w.size) return;
  const full = slots === w.size || games === w.size;
  if (!full) return;
  const window = [
    team ? "their" : "his",
    w.mode,
    sampleCount(w.size, before.noun),
    common,
  ]
    .filter(Boolean)
    .join(" ");
  if (!w.after?.length) return games === w.size ? window : undefined;
  return [sampleCount(games, after.noun), after.suffix, "among " + window]
    .filter(Boolean)
    .join(" ");
}
const shot: Record<string, string> = {
  "FG%": "from the field",
  "3P%": "from three",
  "FT%": "from the line",
};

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
  if (sample.frequency) {
    return (
      <>
        <SingleHero
          who={who}
          art={art}
          tag={story.heading}
          readings={[
            {
              value: story.value!,
              frequency: style === "Classic",
              unit: style === "Classic" ? story.unit : "",
            },
          ]}
          basis={style === "Classic" ? undefined : story.sample}
        />
        {style === "Classic" ? (
          <p className="matchSummary">
            {who} {cardText(sample.frequency.action)} in{" "}
            <b>{cardText(story.sample!)}</b> {sample.frequency.when} the{" "}
            {cardText(season)}.
          </p>
        ) : (
          <>
            {style === "Comparison" && (
              <div className="differences" aria-hidden="true">
                <span className="barTrack">
                  <span style={{ width: sample.frequency.rate * 100 + "%" }} />
                </span>
              </div>
            )}
            <p className="matchScope">{cardText(season)}</p>
          </>
        )}
      </>
    );
  }
  const phrasing = windowScope(sample);
  const subject =
    s.subject === "team" ? clubName(who).replace(/^the /, "The ") : who;
  const { position } = sample;
  const units = position?.unit ?? story.unit;
  const value = position?.value ?? story.value ?? "";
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
        basis={
          position && style !== "Classic"
            ? [story.sample, attempts].filter(Boolean).join(" · ")
            : attempts
        }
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
          {cardText(
            position
              ? season
              : [sampleCount(games, "games"), season].join(" · "),
          )}
        </p>
      )}
      {story.conditions && <p className="note">{cardText(story.conditions)}</p>}
      {crossing && style !== "Classic" && (
        <p className="note">{cardText(crossing.detail)}</p>
      )}
      {!crossing && !position && story.sentence && (
        <p className="note">
          {sample.pool && style !== "Context"
            ? "Final " +
              (sample.pool.endsWith("defenses") ? "defensive" : "offensive") +
              " rating · Cutoff ties included"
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
