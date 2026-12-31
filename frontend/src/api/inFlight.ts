// Share identical concurrent reads only. Each reader owns its cancellation.
// A rejected or abandoned read must never serve as a retry or a cache hit.
type Flight = {
  controller: AbortController;
  pending: Promise<unknown>;
  readers: number;
};
const pending = new Map<string, Flight>();
export function forgetPending() {
  pending.clear();
}
export function shareRead<T>(
  key: string,
  signal: AbortSignal,
  start: (signal: AbortSignal) => Promise<T>,
): Promise<T> {
  signal.throwIfAborted();
  let flight = pending.get(key);
  if (!flight) {
    if (pending.size >= 12) return start(signal);
    const controller = new AbortController();
    const request = start(controller.signal);
    flight = { controller, pending: request, readers: 0 };
    pending.set(key, flight);
  }
  const shared = flight;
  shared.readers++;
  return new Promise<T>((resolve, reject) => {
    function release() {
      signal.removeEventListener("abort", abort);
      if (--shared.readers === 0 && pending.get(key) === shared)
        pending.delete(key);
    }
    function abort() {
      release();
      if (!shared.readers) shared.controller.abort();
      reject(signal.reason);
    }
    signal.addEventListener("abort", abort, { once: true });
    shared.pending.then(
      (data) => {
        if (signal.aborted) return;
        release();
        resolve(data as T);
      },
      (error) => {
        if (signal.aborted) return;
        release();
        reject(error);
      },
    );
  });
}
