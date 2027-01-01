import { useEffect, useRef, useState } from "react";
import { fetchBox, type GameBox } from "../../api/client";
import { ApiRequestError } from "../../api/requestError";
import type { Game, GameRequest } from "../../api/search";
import RetryButton from "../RetryButton";

/** Supplement the already usable final without letting a slow season check
 * replace another game, or replacing a good box with a failed update. */
export default function BoxParticipation({
  game,
  scope,
  box,
  update,
}: {
  game: Game;
  scope: Pick<GameRequest, "season" | "season_type">;
  box: GameBox;
  update: (next: GameBox) => void;
}) {
  const active = useRef<AbortController | null>(null);
  const [loading, wait] = useState(false);
  const [failure, fail] = useState<Error>();
  useEffect(() => () => active.current?.abort(), []);
  const report = box.nonparticipants;
  const check = async () => {
    const controller = new AbortController();
    active.current = controller;
    wait(true);
    fail(undefined);
    try {
      const result = await fetchBox(
        game,
        scope,
        box.generation,
        AbortSignal.any([controller.signal, AbortSignal.timeout(21000)]),
        true,
      );
      if (!controller.signal.aborted) update(result);
    } catch (error) {
      if (!controller.signal.aborted) {
        fail(
          error instanceof Error && error.name !== "TimeoutError"
            ? error
            : Error(
                "The season inactive report didn't load. The original box is still shown.",
              ),
        );
      }
    } finally {
      if (!controller.signal.aborted) wait(false);
    }
  };
  const retry = failure instanceof ApiRequestError ? failure : undefined;
  const players = box.teams.flatMap((team) => team.players);
  const missingRoles = players.some(
    (p) => p.participation === "played" && !p.role,
  );
  return (
    <section aria-label="Participation coverage" className="boxParticipation">
      {missingRoles && (
        <small>Starter and bench roles unavailable for unmarked players.</small>
      )}
      {players.some((p) => p.participation === "unknown") && (
        <small className="caution">
          Unverified participation or team assignment. Affected player credits
          are withheld.
        </small>
      )}
      {report?.status === "unverified" ? (
        <small>Additional participation records could not be verified.</small>
      ) : report?.status === "listed" ? (
        <small>
          Only listed nonparticipants are shown. Omission does not establish
          roster status.
        </small>
      ) : (
        <small>No separate game-day participation report available.</small>
      )}
      {report?.inactive_checked && (
        <small role="status">Season inactive report checked.</small>
      )}
      {failure && <small role="alert">{failure.message}</small>}
      {loading ? (
        <span role="status">
          Checking season inactive report…{" "}
          <button
            type="button"
            onClick={() => {
              active.current?.abort();
              wait(false);
            }}
          >
            Cancel
          </button>
        </span>
      ) : report?.inactive_available && retry?.code !== "generation_changed" ? (
        <RetryButton
          until={retry?.retryAt}
          label={
            failure ? "Retry inactive report" : "Check season inactive report"
          }
          onClick={check}
        />
      ) : null}
    </section>
  );
}
