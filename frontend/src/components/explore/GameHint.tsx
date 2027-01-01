import { scopeParts } from "./answerScope";
import type { Answer } from "./answer";
import "./evidence.css";

// Identify the real drill target. On a board the name opens a profile,
// whereas the GP value opens the log. Don't label unrelated research steps.
export default function GameHint({
  answer,
  target,
}: {
  answer: Answer;
  target?: "GP" | "split";
}) {
  if (answer.court?.frame?.lineup) return null;
  if (target === "GP")
    return (
      <small className="gameCue">
        Select a name for details or GP for games
      </small>
    );
  if (target === "split" || answer.presenceLogs)
    return (
      <small className="gameCue">Select a split to show its game log</small>
    );
  if (answer.provisional?.outcomes)
    return (
      <small className="gameCue">
        Select the {answer.subject} for available games
      </small>
    );
  if (answer.provisional?.histories)
    return (
      <small className="gameCue">
        Select the {answer.subject} for one possible game log
      </small>
    );
  if (answer.bounded)
    return (
      <small className="gameCue">Select a sample for available games</small>
    );
  if (answer.linked || answer.pool)
    return <small className="gameCue">Select a sample for games</small>;
  if (answer.ranking?.entry)
    return <small className="gameCue">{answer.ranking.entry.cue}</small>;
  if (answer.dated)
    return <small className="gameCue">Select a game for details</small>;
  if (answer.series)
    return <small className="gameCue">Select a date for game details</small>;
  // When a count is filtered, the number in the table is not GP.
  // Keep the ordered selection next to the instruction that opens it.
  const counted =
    (answer.lists || answer.listing || answer.subjects) &&
    answer.measures.some((c) => c.metric === "games") &&
    answer.steps.some((s) => "stat" in s || "op" in s)
      ? scopeParts(answer, "sample").join(" · ")
      : undefined;
  const key =
    (answer.streak?.names ? "streak" : undefined) ??
    answer.field?.key ??
    (answer.summary?.club ? answer.summary.listing.splits.by : undefined) ??
    (answer.by.length === 1 &&
    (answer.by[0] === "team" || answer.by[0] === "player")
      ? answer.by[0]
      : undefined) ??
    (answer.listing?.splits || answer.dimension ? "split" : answer.subject);
  return (
    <small className="gameCue">
      {counted && counted + " · "}Select {key === "opponent" ? "an" : "a"} {key}{" "}
      for{" "}
      {answer.observed?.appearances ||
      (answer.outputs?.series?.axis === "team" &&
        answer.outputs.series.stage.kind === "summary")
        ? "appearances"
        : "games"}
    </small>
  );
}
