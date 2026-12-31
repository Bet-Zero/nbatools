import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import NoResultDisplay from "../components/NoResultDisplay";
import Loading from "../components/Loading";
import ErrorBox from "../components/ErrorBox";

describe("NoResultDisplay", () => {
  it.each([
    ["2026-11-25", "2026-11-25", "on 2026-11-25"],
    ["2026-03-01", "2026-07-27", "from 2026-03-01 through 2026-07-27"],
    [null, "2026-07-27", "through 2026-07-27"],
    ["2026-03-01", null, "from 2026-03-01 onward"],
  ])("keeps requested date coverage visible for %s to %s", (start, end, window) => {
    render(<NoResultDisplay reason="no_data" status="no_result" metadata={{
      team: "Cavaliers", season: "2025-26", start_date: start, end_date: end,
    }} />);
    expect(screen.getByText(`Data is unavailable for Cavaliers ${window}.`)).toBeInTheDocument();
    expect(screen.queryByText("Data is not available for Cavaliers in 2025-26.")).not.toBeInTheDocument();
  });
  it.each([ ["game", "appearances anywhere in each game"], ["opponent", "appearances for the opposing team"] ])("labels an empty %s appearance sample", (scope, explanation) => {
    render(<NoResultDisplay reason="no_match" status="no_result" metadata={{without_player: "Stephen Curry", participation_scope: scope}} />);
    expect(screen.getByText(new RegExp(explanation))).toBeInTheDocument();
    expect(screen.queryByText(/Verified nonmembers are excluded|0-0/)).not.toBeInTheDocument();
  });
  it("labels a known-empty team-scoped sample without excluding nonmembers", () => {
    render(<NoResultDisplay reason="no_match" status="no_result"
      metadata={{season: "2024-25", with_player: "Stephen Curry", participation_scope: "team"}} />);
    expect(screen.getByText(/No selected games matched this team-appearance condition/)).toBeInTheDocument();
    expect(screen.getByText(/Before joining and after leaving are included/)).toBeInTheDocument();
    expect(screen.queryByText(/Verified nonmembers are excluded|0-0/)).not.toBeInTheDocument();
  });

  it("keeps an empty eligible participation sample distinct from no NBA games or a zero record", () => {
    render(<NoResultDisplay reason="no_match" status="no_result"
      metadata={{season: "2025-26", without_player: "Jimmy Butler", start_date: "2025-10-29", end_date: "2025-10-29"}} />);
    expect(screen.getByText(/No eligible games matched all requested conditions/)).toBeInTheDocument();
    expect(screen.getByText(/Verified nonmembers are excluded/)).toBeInTheDocument();
    expect(screen.queryByText(/No NBA games matched|0-0/)).not.toBeInTheDocument();
  });

  it.each([
    ["filter_not_supported", ["unresolved_player_availability"], []],
    ["filter_not_supported", ["multi_player_availability"], []],
    ["unsupported", [], ["Incomplete game-day participation coverage for Jayson Tatum"]],
    ["unsupported", [], ["Incomplete team appearance coverage for Stephen Curry"]],
  ])("explains unverified participation rather than an unavailable statistic (%s)", (reason, filters, notes) => {
    render(<NoResultDisplay reason={reason as string} status="no_result"
      metadata={{season: "2025-26", stat: "pts", unsupported_filters: filters as string[]}}
      notes={notes as string[]} />);
    expect(screen.getByText("Participation Not Verified")).toBeInTheDocument();
    expect(screen.getByText(/Missing records establish neither a missed game nor nonmembership/)).toBeInTheDocument();
    expect(screen.getByText(/Requested season: 2025-26/)).toBeInTheDocument();
    expect(screen.queryByText(/Points is not available|Try one condition at a time|0-0/)).not.toBeInTheDocument();
  });

  function openDetails() {
    fireEvent.click(screen.getByText("Details"));
  }

  it("shows no results for no_result status", () => {
    render(<NoResultDisplay reason="no_match" status="no_result" />);
    expect(screen.getByText("No Matching Results")).toBeInTheDocument();
    expect(
      screen.getByText("No games or records matched the query filters."),
    ).toBeInTheDocument();
  });

  it("formats date ranges in no-match copy without raw ISO dates", () => {
    render(
      <NoResultDisplay
        reason="no_match"
        status="no_result"
        notes={["No games matched the specified filters"]}
        metadata={{
          route: "season_leaders",
          stat: "pts",
          start_date: "2026-04-01",
          end_date: "2026-04-12",
        }}
      />,
    );

    expect(
      screen.getByText("No NBA games matched Apr 1\u201312, 2026."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/2026-04-01/)).not.toBeInTheDocument();
    expect(screen.queryByText(/2026-04-12/)).not.toBeInTheDocument();
  });

  it("shows error variant for error status", () => {
    render(<NoResultDisplay reason="error" status="error" />);
    expect(screen.getByText("Query Error")).toBeInTheDocument();
  });

  it("shows default message when no reason", () => {
    render(<NoResultDisplay reason={null} status="no_result" />);
    expect(screen.getByText("No Results")).toBeInTheDocument();
    expect(screen.getByText("No matching data found.")).toBeInTheDocument();
  });

  it("shows unsupported variant", () => {
    render(
      <NoResultDisplay
        reason="unsupported"
        status="no_result"
        notes={["Cannot use both home_only and away_only"]}
      />,
    );
    expect(screen.getByText("Can't answer that one yet")).toBeInTheDocument();
    expect(
      screen.getByText(
        "That combination isn't supported yet. Try simplifying the question or removing a filter.",
      ),
    ).toBeInTheDocument();
    openDetails();
    expect(
      screen.getByText(/Cannot use both home_only and away_only/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Result details")).toHaveTextContent("Note");
  });

  it("humanizes backend column names in primary unsupported copy", () => {
    render(
      <NoResultDisplay
        reason="Column 'def_rating' not available"
        status="no_result"
      />,
    );

    expect(
      screen.getByText(
        "Defensive rating is not available in the current dataset.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Column 'def_rating' not available"),
    ).not.toBeInTheDocument();
  });

  it("describes an unsupported named-team condition without claiming missing points", () => {
    render(
      <NoResultDisplay
        reason="filter_not_supported"
        status="no_result"
        metadata={{
          route: "team_record",
          team: "LAL",
          stat: "pts",
          unsupported_filters: ["other_team_stat"],
        }}
      />,
    );
    expect(screen.getByText("Unavailable Filter")).toBeInTheDocument();
    expect(
      screen.getByText(
        "A condition on another named team's statistics is not supported for this sample yet.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("Points is not available for this query.")).not.toBeInTheDocument();
    expect(screen.queryByText("No Matching Results")).not.toBeInTheDocument();
  });

  it("shows ambiguous variant", () => {
    render(<NoResultDisplay reason="ambiguous" status="no_result" />);
    expect(screen.getByText("Ambiguous Query")).toBeInTheDocument();
    expect(
      screen.getByText(/matched multiple possible entities/),
    ).toBeInTheDocument();
  });

  it("shows public copy and scoped suggestions for bare player comparison ambiguity", () => {
    render(
      <NoResultDisplay
        reason="ambiguous_query"
        status="no_result"
        metadata={{
          ambiguous_intent: "bare_player_vs_player",
          clarification_options: [
            {
              intent: "player_stat_comparison",
              query: "Compare LeBron James and Kevin Durant this season",
            },
            {
              intent: "player_opponent_games",
              query: "LeBron James stats vs Kevin Durant",
            },
          ],
        }}
        query="LeBron vs KD"
      />,
    );

    expect(screen.getByText("Ambiguous Query")).toBeInTheDocument();
    expect(
      screen.getByText(/This could mean a few different things/),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Suggested queries")).toHaveTextContent(
      "Compare LeBron James and Kevin Durant this season",
    );
    expect(screen.getByLabelText("Suggested queries")).toHaveTextContent(
      "LeBron James stats vs Kevin Durant",
    );
    expect(screen.queryByText("ambiguous_query")).not.toBeInTheDocument();
  });

  it.each([false, true])("describes unsupported participation combinations without inventing a with/without pair (mixed=%s)", (mixed) => {
    render(
      <NoResultDisplay
        reason="filter_not_supported"
        status="no_result"
        metadata={{
          with_player: "Jayson Tatum",
          without_player: mixed ? "Gabe Vincent" : null,
          unsupported_filters: ["multi_player_availability"],
        }}
        notes={[
          "multi-player availability filters are not supported with current data; try a single-player absence query such as 'Lakers record without LeBron' (blocked: multi_player_availability)",
        ]}
      />,
    );

    expect(
      screen.getByText(
        "The requested player participation conditions could not be verified for this sample. Missing records establish neither a missed game nor nonmembership.",
      ),
    ).toBeInTheDocument();
  });

  it("keeps unavailable medical status distinct from participation combinations", () => {
    render(
      <NoResultDisplay
        reason="filter_not_supported"
        status="no_result"
        metadata={{
          unsupported_filters: ["multi_player_availability", "availability_status"],
          unsupported_availability: { condition: "medical clearance" },
        }}
      />,
    );

    expect(screen.getByText(
      "The requested filter or metric is not available in the current dataset.",
    )).toBeInTheDocument();
    expect(screen.queryByText("Participation Not Verified")).not.toBeInTheDocument();
    expect(screen.queryByText(/Try one condition at a time/)).not.toBeInTheDocument();
  });

  it("does not relabel an unrelated unavailable metric as unverified participation", () => {
    render(<NoResultDisplay reason="filter_not_supported" status="no_result"
      metadata={{stat: "pts", unsupported_filters: ["unrelated_metric"]}} />);
    expect(screen.getByText("Points is not available for this query.")).toBeInTheDocument();
    expect(screen.queryByText("Participation Not Verified")).not.toBeInTheDocument();
  });

  it("shows entity disambiguation candidates when provided", () => {
    render(
      <NoResultDisplay
        reason="ambiguous"
        status="no_result"
        metadata={{
          candidates: [
            { display_name: "Jaylen Brown", team_abbr: "BOS" },
            { display_name: "Bruce Brown", team_abbr: "NOP" },
            { display_name: "Anthony Brown", team_abbr: null },
          ],
        }}
      />,
    );

    expect(
      screen.getByLabelText("Disambiguation suggestions"),
    ).toHaveTextContent(
      "Did you mean: Jaylen Brown (BOS), Bruce Brown (NOP), or Anthony Brown (free agent)?",
    );
  });

  it("shows suggested query text for fragment ambiguity", () => {
    render(
      <NoResultDisplay
        reason="ambiguous"
        status="no_result"
        metadata={{
          suggested_queries: [
            "how many triple doubles has Jokic had this season",
            "list Jokic triple doubles this season",
          ],
        }}
      />,
    );

    expect(screen.getByLabelText("Suggested queries")).toHaveTextContent(
      "Try one of these:",
    );
    expect(
      screen.getByText("how many triple doubles has Jokic had this season"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("list Jokic triple doubles this season"),
    ).toBeInTheDocument();
  });

  it("does not show suggestions for unsupported reason", () => {
    render(<NoResultDisplay reason="unsupported" status="no_result" />);
    expect(
      screen.queryByLabelText("Suggested next steps"),
    ).not.toBeInTheDocument();
  });

  it("does not show suggestions for ambiguous or unrouted reasons", () => {
    const { rerender } = render(
      <NoResultDisplay reason="ambiguous" status="no_result" />,
    );
    expect(
      screen.queryByLabelText("Suggested next steps"),
    ).not.toBeInTheDocument();

    rerender(<NoResultDisplay reason="unrouted" status="no_result" />);
    expect(screen.getByText("Can't answer that one yet")).toBeInTheDocument();
    expect(
      screen.queryByLabelText("Suggested next steps"),
    ).not.toBeInTheDocument();
  });

  it("shows suggestions for no_match reason", () => {
    render(<NoResultDisplay reason="no_match" status="no_result" />);
    expect(screen.getByLabelText("Suggested next steps")).toBeInTheDocument();
  });

  it("names the unavailable requested player and season without claiming an executed empty sample", () => {
    render(<NoResultDisplay reason="no_data" status="no_result" metadata={{ player_context: { player_id: 201939, player_name: "Stephen Curry" }, player: "Stephen Curry", season: "2026-27" }} />);
    expect(screen.getByText("Data is not available for Stephen Curry in 2026-27.")).toBeVisible();
    expect(screen.queryByLabelText("Result context")).not.toBeInTheDocument();
    expect(screen.queryByText(/0 games/)).not.toBeInTheDocument();
  });

  it("shows supplied caveats in details", () => {
    render(
      <NoResultDisplay
        reason="no_data"
        status="no_result"
        caveats={["Recent games may not be loaded yet"]}
      />,
    );
    openDetails();
    expect(screen.getByLabelText("Result details")).toHaveTextContent("Caveat");
    expect(
      screen.getByText(/Recent games may not be loaded yet/),
    ).toBeInTheDocument();
  });

  it("shows neutral empty-section state for ok responses without rows", () => {
    render(<NoResultDisplay reason="empty_sections" status="ok" />);
    expect(screen.getByText("No Displayable Rows")).toBeInTheDocument();
    expect(
      screen.queryByLabelText("Suggested next steps"),
    ).not.toBeInTheDocument();
  });
});

describe("Loading", () => {
  it("renders loading text", () => {
    render(<Loading />);
    expect(screen.getByText("Searching NBA data\u2026")).toBeInTheDocument();
    const status = screen.getByRole("status");
    expect(status).toHaveAttribute("aria-live", "polite");
    expect(status).toHaveAttribute("aria-busy", "true");
  });

  it("renders a compact result-preview skeleton", () => {
    render(<Loading />);
    expect(screen.getByLabelText("Loading result preview")).toBeInTheDocument();
    expect(
      screen.getByLabelText("Loading result metadata"),
    ).toBeInTheDocument();
    expect(
      screen.getByLabelText("Loading summary preview"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Loading result rows")).toBeInTheDocument();
  });
});

describe("ErrorBox", () => {
  it("renders error message", () => {
    render(<ErrorBox message="Connection refused" />);
    expect(screen.getByText("Connection refused")).toBeInTheDocument();
    expect(screen.getByText("Search interrupted")).toBeInTheDocument();
    expect(screen.getByLabelText("Failure details")).toBeInTheDocument();
  });

  it("renders retry action when provided", () => {
    const onRetry = vi.fn();
    render(
      <ErrorBox
        message="Network request failed"
        onRetry={onRetry}
        retryLabel="Retry query"
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Retry query" }));
    expect(onRetry).toHaveBeenCalledOnce();
  });

  it("renders offline messaging distinctly", () => {
    render(<ErrorBox message="Failed to fetch" apiOnline={false} />);
    expect(screen.getByText("Search is offline")).toBeInTheDocument();
    expect(screen.queryByText("Search interrupted")).toBeNull();
  });
});
