import { useState } from "react";
import { splitPhrase } from "../../lib/search";
import { validDirection } from "../../lib/answerLink";
import type { GameRequest, GameResult, Identity } from "../../api/search";
import { useIdentities } from "../builder/inputs";
import { Segments, SeasonChoice } from "./Controls";
import { competitions, outcomes } from "./choices";
import EntityPicker from "./EntityPicker";
import QuickForm from "./QuickForm";
import { QuickMeasures } from "./SplitMeasures";
import {
  ordinarySplit,
  participant,
  resultFilter,
  splitConstraints,
  splitDimension,
  splitInfo,
  splitTitle,
  venueFilter,
  withOutcome,
} from "./split";

export default function QuickSplit({
  result,
  apply,
  edit,
  cancel,
}: {
  result: GameResult;
  apply: (request: GameRequest) => void;
  edit: (request: GameRequest) => void;
  cancel: () => void;
}) {
  const [q, change] = useState(result.request);
  const club = q.subject === "team";
  const dimension = splitDimension(q);
  const [subject, setSubject] = useState<Identity>();
  const [partner, setPartner] = useState<Identity>();
  const [lookup, enable] = useState(false);
  const { names, retry } = useIdentities(q, lookup, result.generation);
  const { player, name } = splitInfo(result);
  const previous = participant(q);
  const state = q.split_by_player ? "both" : previous?.state;
  const a = subject || {
    id: club ? q.team_ids![0] : q.player_ids![0],
    name: player || (club ? "Team" : "Player"),
  };
  const b = partner || {
    id: q.split_by_player || previous?.player_id || 0,
    name,
  };
  function participation(next: string) {
    const presence = {
      ...previous,
      player_id: b.id,
      state: next as "with" | "without",
    };
    return {
      ...q,
      ...(club ? { team_ids: [a.id] } : { player_ids: [a.id] }),
      split_by_player: next === "both" ? b.id : null,
      steps:
        next === "both"
          ? q.steps.filter((s) => s !== previous)
          : previous
            ? q.steps.map((s) => (s === previous ? presence : s))
            : [...q.steps, presence],
    };
  }
  const next = dimension
    ? { ...q, ...(club ? { team_ids: [a.id] } : { player_ids: [a.id] }) }
    : participation(state!);
  const venue = venueFilter(q);
  const outcome = resultFilter(q);
  const condition = [
    venue,
    outcome === "W"
      ? "wins"
      : outcome === "L"
        ? "losses"
        : venue
          ? "games"
          : "",
  ]
    .filter(Boolean)
    .join(" ");
  const context = splitConstraints({ ...result, request: q });
  return (
    <QuickForm
      request={next}
      apply={apply}
      edit={edit}
      cancel={cancel}
      error={
        !dimension && !club && a.id === b.id
          ? "Choose two different players."
          : !validDirection(next)
            ? "A difference needs one comparable measure. Choose Both to compare a full line."
            : undefined
      }
    >
      <div className="questionPreview" aria-live="polite">
        <b>Your question</b>
        {a.name}’s {splitTitle(q)}{" "}
        {dimension
          ? "by " + dimension
          : (state === "both" ? splitPhrase(q).toLowerCase() : state) +
            " " +
            b.name}
        {condition && " in " + condition} during the{" "}
        {q.season.replace("-", "–")} {q.season_type.toLowerCase()}.
        {context && <div>{context}</div>}
      </div>
      <QuickMeasures q={q} change={change} />
      {dimension ? (
        <Segments
          label="Split by"
          value={dimension}
          choices={
            club
              ? [
                  ["venue", "Venue"],
                  ["outcome", "Outcome"],
                ]
              : [
                  ["venue", "Venue"],
                  ["outcome", "Outcome"],
                  ["role", "Role"],
                ]
          }
          onPick={(by: "venue" | "role" | "outcome") =>
            change({ ...q, group_by: [club ? "team" : "player", by] })
          }
        />
      ) : (
        <Segments
          label={b.name}
          value={q.split_difference ? undefined : state}
          choices={[
            ["without", "Without"],
            ["with", "With"],
            ["both", "Both"],
          ]}
          onPick={(next) => change(ordinarySplit(participation(next)))}
        />
      )}
      <Segments
        label="Game result"
        choices={outcomes}
        value={outcome || ""}
        onPick={(v) => change(withOutcome(q, v))}
      />
      <SeasonChoice
        initial={result.request.season}
        value={q.season}
        onPick={(season) => change({ ...q, season })}
      />
      <Segments
        label="Competition"
        choices={competitions}
        value={q.season_type}
        onPick={(season_type) => change({ ...q, season_type })}
      />
      <div className="moreEdits">
        <details
          open={
            !!venue || !!result.request.start_date || !!result.request.end_date
          }
        >
          <summary>Venue and dates</summary>
          <div className="moreControls">
            <Segments
              label="Venue"
              value={venue ?? ""}
              choices={
                [
                  ["", "All"],
                  ["home", "Home"],
                  ["away", "Away"],
                  ["neutral", "Neutral"],
                ] as const
              }
              onPick={(v) =>
                change({
                  ...q,
                  steps: !v
                    ? q.steps.filter((s) => !("venue" in s))
                    : venue
                      ? q.steps.map((s) => ("venue" in s ? { venue: v } : s))
                      : [...q.steps, { venue: v }],
                })
              }
            />
            <label>
              From date
              <input
                type="date"
                value={q.start_date ?? ""}
                max={q.end_date ?? undefined}
                onChange={(e) =>
                  change({ ...q, start_date: e.target.value || null })
                }
              />
            </label>
            <label>
              Through date
              <input
                type="date"
                value={q.end_date ?? ""}
                min={q.start_date ?? undefined}
                onChange={(e) =>
                  change({ ...q, end_date: e.target.value || null })
                }
              />
            </label>
          </div>
        </details>
        <details onToggle={(e) => enable(e.currentTarget.open)}>
          <summary>
            {dimension
              ? club
                ? "Change team"
                : "Change player"
              : club
                ? "Change team or player"
                : "Change players"}
          </summary>
          <div className="moreControls">
            <EntityPicker
              season={q.season}
              label={club ? "Team" : "Player"}
              team={club}
              selected={a}
              onPick={setSubject}
              options={names && (club ? names.teams : names.players)}
              omit={club ? undefined : b.id}
              retry={retry}
            />
            {!dimension && (
              <EntityPicker
                season={q.season}
                label="Other player"
                selected={b}
                onPick={setPartner}
                options={names && names.players}
                omit={club ? undefined : a.id}
                retry={retry}
              />
            )}
          </div>
        </details>
      </div>
    </QuickForm>
  );
}
