import { lazy, Suspense } from "react";
import type { EditorProps } from "./explore/PairEditor";

function editorUnavailable() {
  return {
    default: () => (
      <p role="alert">
        This editor couldn’t load. You can still use Guided search or type a
        question. Reload the page to try the editor again.
      </p>
    ),
  };
}

// Asking a question and inspecting the answer do not require the editors.
export const SearchForm = lazy(() =>
  import("./SearchForm").catch(editorUnavailable),
);
export const StudyBuilder = lazy(() =>
  import("./study/StudyBuilder").catch(editorUnavailable),
);

const MatchupEditor = lazy(() =>
  import("./explore/PairEditor")
    .then(({ PairEditor }) => ({ default: PairEditor }))
    .catch(editorUnavailable),
);

export function PairEditor(props: EditorProps) {
  return (
    <Suspense fallback={<p role="status">Opening editor…</p>}>
      <MatchupEditor {...props} />
    </Suspense>
  );
}
