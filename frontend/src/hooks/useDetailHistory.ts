import { useEffectEvent, useId, useLayoutEffect, useRef } from "react";

// History holds only an opaque id. The corresponding opener validates the
// original game or row against its current answer before restoring a detail.
const openers = new Map<string, () => boolean>();

export function restoreDetail() {
  const id = history.state?.detail;
  // A stale Forward entry (e.g. a removed game after filtering) must not
  // leave an invisible dialog between the answer and its previous page.
  if (id && !openers.get(id)?.()) history.back();
}

export default function useDetailHistory<T>(
  kind: "nbaPerson" | "nbaBox",
  reopen: (target: T) => boolean,
) {
  const id = useId();
  const last = useRef<T | undefined>(undefined);
  const restore = useEffectEvent(
    () => last.current !== undefined && reopen(last.current),
  );
  useLayoutEffect(() => {
    openers.set(id, () => restore());
    return () => {
      openers.delete(id);
    };
  }, [id]);
  return (target: T) => {
    last.current = target;
    history.pushState({ ...history.state, [kind]: true, detail: id }, "");
  };
}
