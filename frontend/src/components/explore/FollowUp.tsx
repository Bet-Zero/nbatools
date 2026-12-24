import { useContext, useLayoutEffect, useRef, useState } from "react";
import type { ResolvedRequest } from "../../api/study";
import { Settings } from "../../hooks/preferences";
import { budgetError, validRequest } from "../../lib/answerLink";
import type { Change } from "./refine";

export default function FollowUp<Q extends ResolvedRequest>({
  changes,
  apply,
  examples,
  placeholder,
  edit,
}: {
  changes: (words: string) => Change<Q>[];
  apply: (request: Q) => void;
  examples: string[];
  placeholder?: string;
  edit: () => void;
}) {
  const { prefs } = useContext(Settings);
  const [text, type] = useState("");
  const [choices, choose] = useState<Change<Q>[]>([]);
  const [error, fail] = useState("");
  const form = useRef<HTMLFormElement>(null);
  useLayoutEffect(() => {
    form.current?.scrollIntoView?.({ block: "nearest" });
  }, [choices.length, error]);
  function run(q: Q) {
    if (!validRequest(q))
      return fail(
        "That change conflicts with the question. Check the conditions in Quick edit.",
      );
    const issue = budgetError({ request: q });
    if (issue) return fail(issue);
    apply(q);
  }
  function submit(words: string) {
    const options = changes(words);
    type(words);
    choose([]);
    fail("");
    if (!options.length)
      return fail(
        "I couldn’t match that change to this answer. Name the measure, filter or step, or use Quick edit.",
      );
    if (options.length === 1) run(options[0].request);
    else choose(options);
  }
  return (
    <form
      ref={form}
      className="subpanel followUp"
      onSubmit={(e) => {
        e.preventDefault();
        submit(text);
      }}
    >
      <label>
        Follow up
        <input
          autoFocus
          value={text}
          maxLength={300}
          placeholder={placeholder ?? examples[0]}
          onKeyDown={(e) => {
            if (e.key === "Enter" && e.nativeEvent.isComposing)
              e.preventDefault();
          }}
          onChange={(e) => {
            type(e.target.value);
            choose([]);
            fail("");
          }}
        />
      </label>
      <button type="submit">Apply</button>
      {choices.length ? (
        <div role="group" aria-label="Choose one change">
          <p role="status">Which part should change?</p>
          {choices.map(({ title, request }, i) => (
            <button key={i} type="button" onClick={() => run(request)}>
              {title}
            </button>
          ))}
        </div>
      ) : (
        prefs.follow &&
        examples
          .filter((x) => changes(x).some((c) => validRequest(c.request)))
          .map((v) => (
            <button type="button" key={v} onClick={() => submit(v)}>
              {v}
            </button>
          ))
      )}
      {error && <p role="alert">{error}</p>}
      {(error || choices.length > 0) && (
        <button type="button" onClick={edit}>
          Edit conditions
        </button>
      )}
    </form>
  );
}
