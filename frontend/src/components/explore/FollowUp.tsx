import { useContext, useLayoutEffect, useRef, useState } from "react";
import type { ResolvedRequest } from "../../api/study";
import { FollowUpAction } from "../../hooks/useSearch";
import { Settings } from "../../hooks/preferences";
import { budgetError, validRequest } from "../../lib/answerLink";
import type { Change } from "./refine";
import { suggestionsFor } from "./prompts";
import Icon from "./Icon";
import "./follow.css";

export default function FollowUp<Q extends ResolvedRequest>({
  current,
  changes,
  apply,
  examples,
  edit,
  close,
}: {
  current: Q;
  changes: (words: string) => Change<Q>[];
  apply: (request: Q) => void;
  examples: string[];
  edit: () => void;
  close: () => void;
}) {
  const contextual = useContext(FollowUpAction);
  const { prefs } = useContext(Settings);
  const [text, type] = useState("");
  const [choices, choose] = useState<Change<Q>[]>([]);
  const [error, fail] = useState("");
  const form = useRef<HTMLFormElement>(null);
  useLayoutEffect(() => {
    const input = form.current?.querySelector("input");
    input?.focus({ preventScroll: true });
    input?.scrollIntoView?.({ block: "nearest" });
  }, []);
  useLayoutEffect(() => {
    if (choices.length || error)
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
    if (!words.trim() || contextual?.busy) return;
    const options = changes(words);
    type(words);
    choose([]);
    fail("");
    if (!options.length && contextual) return contextual.submit(words);
    if (!options.length)
      return fail(
        "I couldn’t match that change. Try a stat, a filter or a season.",
      );
    if (options.length === 1) run(options[0].request);
    else choose(options);
  }
  return (
    <form
      ref={form}
      className="followUp"
      onSubmit={(e) => {
        e.preventDefault();
        submit(text);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && !e.nativeEvent.isComposing) {
          e.preventDefault();
          const trigger = (
            form.current?.closest(".researchTools") ??
            form.current?.closest(".explore")
          )?.querySelector<HTMLButtonElement>("button[data-follow]");
          if (contextual?.busy) contextual.cancel();
          close();
          trigger?.focus({ preventScroll: true });
        }
      }}
    >
      <div className="replyField">
        <Icon name="follow" size={19} />
        <input
          aria-label="Follow up"
          enterKeyHint="send"
          autoComplete="off"
          value={text}
          maxLength={300}
          placeholder="Ask a follow-up…"
          onKeyDown={(e) => {
            if (e.key === "Enter" && e.nativeEvent.isComposing)
              e.preventDefault();
          }}
          onChange={(e) => {
            if (contextual?.busy) contextual.cancel();
            type(e.target.value);
            choose([]);
            fail("");
          }}
        />
        <button
          type="submit"
          aria-label="Apply"
          disabled={!text.trim() || contextual?.busy}
        >
          <Icon name="submit" />
        </button>
      </div>
      {choices.length ? (
        <>
          <p role="status">Which part should change?</p>
          <div
            role="group"
            className="suggestedEdits"
            aria-label="Choose one change"
          >
            {choices.map(({ title, request }, i) => (
              <button key={i} type="button" onClick={() => run(request)}>
                {title}
              </button>
            ))}
          </div>
        </>
      ) : (
        prefs.follow &&
        !text && (
          <div className="suggestedEdits">
            {suggestionsFor(current, examples, changes).map((v) => (
              <button type="button" key={v} onClick={() => submit(v)}>
                {v}
              </button>
            ))}
          </div>
        )
      )}
      {error && <p role="alert">{error}</p>}
      {(error || choices.length > 0) && (
        <button type="button" className="remedy" onClick={edit}>
          Edit conditions
        </button>
      )}
    </form>
  );
}
