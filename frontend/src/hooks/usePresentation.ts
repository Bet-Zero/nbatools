import { useLayoutEffect, useState } from "react";
/** Keep local view choices only while the corresponding answer lives in history.
 * A new response, even to identical words, has its own settings and evidence.
 */
const views = new WeakMap<object, Map<string, unknown>>();
export default function usePresentation<T>(
  answer: object,
  field: string,
  initial: T,
) {
  const pair = useState<T>(
    () => (views.get(answer)?.get(field) as T) ?? initial,
  );
  const [value] = pair;
  useLayoutEffect(() => {
    const snapshot = views.get(answer) ?? new Map<string, unknown>();
    snapshot.set(field, value);
    views.set(answer, snapshot);
  }, [answer, field, value]);
  return pair;
}
