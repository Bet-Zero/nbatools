import { ApiRequestError } from "./requestError";

// Mirror the shared query window in http/admission_control.py for bulk reads
// only. Keep response times in this tab, never questions or identifiers. A
// different tab or client can still cause a real 429 and Retry-After.
export const collectionPageSize = 50;
const limit = 10;
const windowMs = 60_000;
const responses: number[] = [];

export function recordQueryResponse() {
  responses.push(performance.now());
  if (responses.length > limit) responses.shift();
}

export function checkContinuation(rowsLeft: number) {
  const pagesLeft = Math.ceil(rowsLeft / collectionPageSize);
  if (responses.length < limit || pagesLeft <= 0) return;
  const now = performance.now();
  if (now >= responses[0] + windowMs) return;
  // After a burst, the first slot to reopen is only good for one page.
  // Offer one manual resume for the remaining batch, up to a full window.
  const ready = responses[Math.min(limit, pagesLeft) - 1] + windowMs;
  throw new ApiRequestError(
    "Paused for the search limit.",
    "rate_limited",
    undefined,
    undefined,
    Math.ceil((ready - now) / 1000),
  );
}
