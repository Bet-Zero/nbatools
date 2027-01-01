import { describe, expect, it, vi, beforeEach } from "vitest";

// Mock fetch globally
const mockFetch = vi.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

// Import after mock is set up
const {
  fetchHealth,
  postQueryFeedback,
  fetchFreshness,
  fetchAdminFeedbackGroups,
  fetchAdminFeedbackGroupDetail,
  fetchAdminFeedbackTriage,
  saveAdminFeedbackTriage,
} = await import("../api/client");

beforeEach(() => {
  mockFetch.mockReset();
  window.history.replaceState(null, "", "/");
});

function jsonResponse(
  data: unknown,
  options: { ok?: boolean; status?: number } = {},
) {
  return {
    ok: options.ok ?? true,
    status: options.status ?? 200,
    text: () => Promise.resolve(JSON.stringify(data)),
  };
}

function textResponse(
  body: string,
  options: { ok?: boolean; status?: number } = {},
) {
  return {
    ok: options.ok ?? true,
    status: options.status ?? 200,
    text: () => Promise.resolve(body),
  };
}

describe("fetchHealth", () => {
  it("returns health response", async () => {
    mockFetch.mockResolvedValueOnce(jsonResponse({ status: "ok", version: "0.5.0" }));
    const result = await fetchHealth();
    expect(result.status).toBe("ok");
    expect(result.version).toBe("0.5.0");
    expect(mockFetch).toHaveBeenCalledWith("/health", undefined);
  });

  it("throws on HTTP error", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({ error: "internal", detail: "boom" }, { ok: false, status: 500 }),
    );
    await expect(fetchHealth()).rejects.toThrow("boom");
  });

  it("throws a diagnostic error for empty HTTP error responses", async () => {
    mockFetch.mockResolvedValueOnce(textResponse("", { ok: false, status: 502 }));

    await expect(fetchHealth()).rejects.toThrow("HTTP 502: empty response body");
  });

  it("throws a diagnostic error for non-JSON responses", async () => {
    mockFetch.mockResolvedValueOnce(
      textResponse("<html>bad gateway</html>", { ok: false, status: 502 }),
    );

    await expect(fetchHealth()).rejects.toThrow(
      "HTTP 502 returned non-JSON response: <html>bad gateway</html>",
    );
  });
});

describe("Request failures", () => {
  it("preserves the machine status, request ID and retry delay for rate limits", async () => {
    mockFetch.mockResolvedValueOnce(new Response(
      JSON.stringify({ error: "rate_limited", detail: "Query request limit exceeded." }),
      { status: 429, headers: { "Retry-After": "17", "X-Request-ID": "req_example" } },
    ));
    await expect(fetchFreshness()).rejects.toMatchObject({
      status: 429, code: "rate_limited", requestId: "req_example", retryAfterSeconds: 17,
    });
  });

  it("describes a non-JSON host deadline without showing infrastructure markup", async () => {
    mockFetch.mockResolvedValueOnce(new Response("<html>host failure</html>", {
      status: 504, headers: { "X-Vercel-Id": "host-request" },
    }));
    await expect(fetchFreshness()).rejects.toMatchObject({
      status: 504, code: "execution_timeout", requestId: "host-request",
      message: "The server timed out before it returned an answer.",
    });
  });

  it("keeps network errors and cancelled requests distinct", async () => {
    const cancellation = new DOMException("Request cancelled", "AbortError");
    mockFetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    mockFetch.mockRejectedValueOnce(cancellation);
    await expect(fetchFreshness()).rejects.toMatchObject({ code: "network_error" });
    await expect(fetchFreshness()).rejects.toBe(cancellation);
  });

});

describe("postQueryFeedback", () => {
  it("submits feedback to the same-origin endpoint", async () => {
    window.history.replaceState(null, "", "/");
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        ok: true,
        feedback_id: "qfb_test",
        stored: true,
        disabled: false,
      }),
    );

    const result = await postQueryFeedback({
      submission_id: "00000000-0000-4000-8000-000000000001",
      query: "Jokic last 10",
      feedback_source: "user_submitted",
      feedback_type: "wrong_answer",
      route: "player_game_summary",
      status: "ok",
      reason: null,
    });

    expect(result.feedback_id).toBe("qfb_test");
    expect(mockFetch).toHaveBeenCalledWith("/query-feedback", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-NBATools-Source-Page": "/",
        "X-NBATools-Idempotency-Key": "00000000-0000-4000-8000-000000000001",
      },
      body: JSON.stringify({
        submission_id: "00000000-0000-4000-8000-000000000001",
        query: "Jokic last 10",
        feedback_source: "user_submitted",
        feedback_type: "wrong_answer",
        route: "player_game_summary",
        status: "ok",
        reason: null,
        source_page: "/",
      }),
    });
  });

  it("throws useful errors for non-JSON feedback responses", async () => {
    mockFetch.mockResolvedValueOnce(
      textResponse("<html>bad gateway</html>", { ok: false, status: 502 }),
    );

    await expect(
      postQueryFeedback({
        query: "Jokic last 10",
        feedback_source: "user_submitted",
        feedback_type: "wrong_answer",
      }),
    ).rejects.toThrow(
      "HTTP 502 returned non-JSON response: <html>bad gateway</html>",
    );
  });

  it("throws useful errors for empty feedback responses", async () => {
    mockFetch.mockResolvedValueOnce(textResponse("", { ok: true, status: 204 }));

    await expect(
      postQueryFeedback({
        query: "Jokic last 10",
        feedback_source: "user_submitted",
        feedback_type: "wrong_answer",
      }),
    ).rejects.toThrow("HTTP 204: empty response body");
  });
});

describe("fetchFreshness", () => {
  it("returns freshness response", async () => {
    const mockResponse = {
      status: "fresh",
      current_through: "2026-04-13",
      checked_at: "2026-04-14T10:00:00",
      seasons: [
        {
          season: "2025-26",
          season_type: "Regular Season",
          status: "fresh",
          current_through: "2026-04-13",
          raw_complete: true,
          processed_complete: true,
          loaded_at: "2026-04-14T09:00:00",
          validation_state: "passed",
          generation_id: "generation-test",
          validation_errors: [],
        },
      ],
      last_refresh_ok: true,
      last_refresh_at: "2026-04-14T09:00:00",
      last_refresh_error: null,
    };
    mockFetch.mockResolvedValueOnce(jsonResponse(mockResponse));

    const result = await fetchFreshness();
    expect(result.status).toBe("fresh");
    expect(result.current_through).toBe("2026-04-13");
    expect(result.seasons).toHaveLength(1);
    expect(mockFetch).toHaveBeenCalledWith("/freshness", undefined);
  });

  it("throws on HTTP error", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse(
        { error: "internal", detail: "server error" },
        { ok: false, status: 500 },
      ),
    );
    await expect(fetchFreshness()).rejects.toThrow("server error");
  });

  it("forwards an abort signal", async () => {
    const controller = new AbortController();
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        status: "unknown",
        current_through: null,
        checked_at: null,
        seasons: [],
        last_refresh_ok: null,
        last_refresh_at: null,
        last_refresh_error: null,
      }),
    );

    await fetchFreshness({ signal: controller.signal });

    expect(mockFetch).toHaveBeenCalledWith("/freshness", {
      signal: controller.signal,
    });
  });
});

describe("admin feedback client", () => {
  it("lists feedback groups with filters and admin token header", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        ok: true,
        source_mode: "r2",
        bucket: "nbatools-data",
        prefix: "query_feedback/preview",
        total_found: 1,
        total_exported: 1,
        excluded_smoke_count: 0,
        group_count: 1,
        groups: [],
      }),
    );

    const result = await fetchAdminFeedbackGroups(
      {
        review_status: "deferred",
        triage_decision: "needs_more_data",
        feedback_source: "user_submitted",
        route: "season_leaders",
        status: "no_result",
        reason: "filter_not_supported",
      },
      { adminToken: "secret" },
    );

    expect(result.group_count).toBe(1);
    expect(mockFetch).toHaveBeenCalledWith(
      "/api/admin/feedback/groups?review_status=deferred&triage_decision=needs_more_data&feedback_source=user_submitted&route=season_leaders&status=no_result&reason=filter_not_supported",
      {
        headers: {
          "X-NBATools-Admin-Token": "secret",
        },
      },
    );
  });

  it("reads group detail and triage overlay", async () => {
    mockFetch
      .mockResolvedValueOnce(
        jsonResponse({
          ok: true,
          group: { group_id: "qfg_123" },
          records: [],
          triage_overlay: { group_id: "qfg_123", review_status: "new" },
          handoff_summary: "Group: qfg_123",
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          ok: true,
          triage_overlay: { group_id: "qfg_123", review_status: "new" },
        }),
      );

    await fetchAdminFeedbackGroupDetail("qfg_123", { adminToken: "secret" });
    await fetchAdminFeedbackTriage("qfg_123", { adminToken: "secret" });

    expect(mockFetch).toHaveBeenNthCalledWith(
      1,
      "/api/admin/feedback/groups/qfg_123",
      {
        headers: {
          "X-NBATools-Admin-Token": "secret",
        },
      },
    );
    expect(mockFetch).toHaveBeenNthCalledWith(
      2,
      "/api/admin/feedback/groups/qfg_123/triage",
      {
        headers: {
          "X-NBATools-Admin-Token": "secret",
        },
      },
    );
  });

  it("saves triage overlay without source-page headers", async () => {
    mockFetch.mockResolvedValueOnce(
      jsonResponse({
        ok: true,
        triage_overlay: {
          group_id: "qfg_123",
          review_status: "reviewed",
          triage_decision: "bug",
        },
      }),
    );

    await saveAdminFeedbackTriage(
      "qfg_123",
      {
        review_status: "reviewed",
        triage_decision: "bug",
        review_notes: "Needs regression coverage.",
        linked_case_or_issue: "RAW-123",
        reviewer_source: "admin_feedback_console",
      },
      { adminToken: "secret" },
    );

    expect(mockFetch).toHaveBeenCalledWith(
      "/api/admin/feedback/groups/qfg_123/triage",
      {
        method: "PUT",
        headers: {
          "Content-Type": "application/json",
          "X-NBATools-Admin-Token": "secret",
        },
        body: JSON.stringify({
          review_status: "reviewed",
          triage_decision: "bug",
          review_notes: "Needs regression coverage.",
          linked_case_or_issue: "RAW-123",
          reviewer_source: "admin_feedback_console",
        }),
      },
    );
  });
});

it("keeps a voluntary retry idempotent and leaves the active search link out of the feedback source", async () => {
  window.history.replaceState(null, "", "/results?draft=local#saved-question");
  const message = {
    submission_id: "00000000-0000-4000-8000-000000000041",
    query: "sample",
    feedback_source: "user_submitted" as const,
    feedback_type: "wrong_answer" as const,
  };
  mockFetch
    .mockResolvedValueOnce(
      textResponse("Try later", { ok: false, status: 503 }),
    )
    .mockResolvedValueOnce(
      jsonResponse({ ok: true, disabled: true, stored: false }),
    );
  await expect(postQueryFeedback(message)).rejects.toThrow();
  expect(mockFetch).toHaveBeenCalledTimes(1);
  await postQueryFeedback(message);
  expect(mockFetch).toHaveBeenCalledTimes(2);
  for (const [, options] of mockFetch.mock.calls) {
    expect(options.headers["X-NBATools-Idempotency-Key"]).toBe(
      message.submission_id,
    );
    expect(JSON.parse(options.body).source_page).toBe("/results");
    expect(options.body).not.toMatch(/draft|saved-question/);
  }
});
