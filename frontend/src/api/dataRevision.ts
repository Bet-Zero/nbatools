// Also invalidate labels in mounted controls when a newer generation
// clears the request caches. This counter is local to the browser tab.
let evidenceRevision = 0;
export function directoryRevision() {
  return evidenceRevision;
}
const listeners = new Set<() => void>();
export function onDirectoryReset(notify: () => void) {
  listeners.add(notify);
  return () => {
    listeners.delete(notify);
  };
}
export function resetDirectory() {
  ++evidenceRevision;
  listeners.forEach((update) => update());
}
