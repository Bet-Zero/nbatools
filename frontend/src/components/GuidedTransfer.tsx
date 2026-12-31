import {
  withoutClause,
  type useGuidedTransfer,
} from "../hooks/useGuidedTransfer";
import type { ResolvedRequest } from "../api/study";
import { definitionText, isDefinition } from "../lib/definitionText";

interface Props {
  transfer: ReturnType<typeof useGuidedTransfer>;
  draft: string;
  open: (q: ResolvedRequest) => void;
  revise: (value: string) => void;
}

export default function GuidedTransfer({
  transfer,
  draft,
  open,
  revise,
}: Props) {
  const { state } = transfer;
  const proposal = state.kind === "blocked" ? state.proposal : undefined;
  const revised =
    state.kind === "blocked" ? withoutClause(draft, state.clause) : undefined;
  return (
    <section className="handoff transfer" aria-label="Transfer question">
      {isDefinition(draft) ? (
        <details>
          <summary>Original definition</summary>
          <pre>{draft}</pre>
        </details>
      ) : (
        <p>Original question · {draft}</p>
      )}
      <button
        type="button"
        disabled={state.kind === "reading"}
        onClick={() => transfer.read(draft, open)}
      >
        Use my question in Guided
      </button>{" "}
      <span role="status">
        {state.kind === "independent"
          ? "Your Guided draft is separate."
          : state.kind === "reading"
            ? "Reading question…"
            : state.kind === "blocked"
              ? state.message
              : "Question ready. " +
                (state.removed ? "Removed “" + state.removed + "”. " : "") +
                "Original wording kept."}
      </span>
      {transfer.pending && (
        <>
          {proposal && (
            <div className="recognized">
              <b>Recognized wording</b>
              <p>{proposal.text}</p>
              <details>
                <summary>Recognized fields</summary>
                <pre>{definitionText(proposal.request)}</pre>
              </details>
              <p>Resolve the remaining wording before running this search.</p>
            </div>
          )}
          <button onClick={() => revise(draft)}>Revise wording</button>
          {state.kind === "blocked" && revised && (
            <button
              onClick={() => {
                if (proposal)
                  transfer.accept(proposal.request, open, state.clause);
                else revise(revised);
              }}
            >
              Remove “{state.clause}” and review{proposal ? " in Guided" : ""}
            </button>
          )}
          <button onClick={transfer.reset}>Keep my independent draft</button>
        </>
      )}
      {state.kind === "loaded" && (
        <button onClick={() => revise(draft)}>
          Return to original wording
        </button>
      )}
    </section>
  );
}
