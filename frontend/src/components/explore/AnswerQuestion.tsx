import { useLayoutEffect, useRef, useState } from "react";
import type { ResolvedRequest } from "../../api/study";
import { definitionText } from "../../lib/definitionText";
import QueryBar from "../QueryBar";
import Icon from "./Icon";
import { keepUnits } from "./cardText";
import "./answerQuestion.css";

type Props = {
  title: string;
  english?: string;
  request: ResolvedRequest;
  editing: boolean;
  change: () => void;
  quick: () => void;
  edit: () => void;
  back?: () => void;
  ask: (text: string) => void;
};

/** English is editable as submitted. Never send a generated caption back
 * through the parser. Exact definitions have a separate, explicit editor. */
export default function AnswerQuestion({
  title,
  english,
  request,
  editing,
  change,
  quick,
  edit,
  back,
  ask,
}: Props) {
  const [text, write] = useState(english ?? "");
  const [definition, setDefinition] = useState<string>();
  const [exact, select] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const previouslyOpen = useRef(false);
  useLayoutEffect(() => {
    if (editing) input.current?.focus({ preventScroll: true });
    else if (previouslyOpen.current)
      opener.current?.focus({ preventScroll: true });
    previouslyOpen.current = editing;
  }, [editing, exact]);
  function cancel() {
    write(english ?? "");
    setDefinition(undefined);
    select(false);
    change();
  }
  if (!editing)
    return (
      <div className="askLine">
        {back ? (
          <button aria-label="Previous answer" onClick={back}>
            <Icon name="back" />
          </button>
        ) : (
          <Icon name="search" size={18} />
        )}
        <button
          className="wording"
          aria-label={title}
          title={title}
          ref={opener}
          onClick={change}
        >
          <span>{keepUnits(title)}</span>
        </button>
        <button aria-label="Quick edit" onClick={quick}>
          <Icon name="edit" />
        </button>
      </div>
    );
  return (
    <div
      className="answerQuestion"
      onKeyDown={(event) => {
        if (
          event.key === "Escape" &&
          !event.defaultPrevented &&
          !event.nativeEvent.isComposing
        )
          cancel();
      }}
    >
      <QueryBar
        ref={input}
        value={exact ? (definition ?? definitionText(request)) : text}
        onChange={exact ? setDefinition : write}
        onSubmit={ask}
        actionLabel="Search"
        suggestOnFocus={false}
        disabled={false}
      />
      <div className="questionActions">
        <button type="button" onClick={edit}>
          <Icon name="sliders" size={15} /> Edit search
        </button>
        <button
          type="button"
          aria-pressed={exact}
          onClick={() => select(!exact)}
        >
          {exact ? "Back to typing" : "Edit definition"}
        </button>
        <button type="button" onClick={cancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}
