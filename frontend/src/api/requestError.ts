import type { SearchProblem } from "./types";
export class ApiRequestError extends Error {
  readonly code: string;
  readonly problem?: SearchProblem;
  readonly status?: number;
  readonly requestId?: string;
  readonly retryAfterSeconds?: number;
  readonly retryAt?: number;

  constructor(
    message: string,
    code: string,
    status?: number,
    requestId?: string,
    retryAfterSeconds?: number,
    problem?: SearchProblem,
  ) {
    super(message);
    this.name = "ApiRequestError";
    this.code = code;
    this.problem = problem;
    this.status = status;
    this.requestId = requestId;
    this.retryAfterSeconds = retryAfterSeconds;
    if (retryAfterSeconds && retryAfterSeconds > 0) {
      const until = Date.now() + retryAfterSeconds * 1000;
      if (Number.isSafeInteger(until)) this.retryAt = until;
    }
  }
}

export function retryAfterSeconds(
  value: string | null | undefined,
): number | undefined {
  if (!value?.trim()) return undefined;
  if (/^\d+$/.test(value)) {
    const seconds = Number(value);
    return Number.isSafeInteger(seconds) ? seconds : undefined;
  }
  const time = Date.parse(value);
  return Number.isFinite(time)
    ? Math.max(0, Math.ceil((time - Date.now()) / 1000))
    : undefined;
}
