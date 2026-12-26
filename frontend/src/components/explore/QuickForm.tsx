import { useState, type ReactNode } from "react";
import type { ResolvedRequest } from "../../api/study";
import { validRequest, budgetError } from "../../lib/answerLink";
import { questionKey } from "../../storage/questionKey";
import { Sheet } from "./Controls";
import Icon from "./Icon";

export default function QuickForm<Q extends ResolvedRequest>({
  cancel,
  request,
  apply,
  edit,
  children,
  error,
}: {
  cancel: () => void;
  request: Q;
  apply: (request: Q) => void;
  edit: (request: Q) => void;
  children: ReactNode;
  error?: string;
}) {
  const [message, setMessage] = useState("");
  const key = questionKey({ query: "", request });
  const [opened] = useState(key);
  const changed = opened !== key;
  function send(run: (request: Q) => void) {
    const issue =
      error ||
      (!validRequest(request)
        ? "Check these choices together, including dates and minimums."
        : budgetError({ request }));
    if (issue) return setMessage(issue);
    cancel();
    run(request);
  }
  return (
    <Sheet title="Quick edit" close={cancel} className="quickEdit">
      <form
        className="sheetForm"
        onSubmit={(e) => {
          e.preventDefault();
          if (changed) send(apply);
        }}
        onChange={() => setMessage("")}
        onClickCapture={() => setMessage("")}
      >
        <div className="sheetBody sheetFlow">
          {children}
          <button
            type="button"
            className="textAction"
            onClick={(e) => {
              if (e.currentTarget.form?.reportValidity()) send(edit);
            }}
          >
            <Icon name="sliders" size={16} />
            Edit question in Guided
          </button>
        </div>
        <div className="sheetActions">
          {(error || message) && <p role="alert">{error || message}</p>}
          <button
            type="submit"
            className="primaryAction"
            disabled={!changed || !!error}
          >
            Update answer
          </button>
        </div>
      </form>
    </Sheet>
  );
}
