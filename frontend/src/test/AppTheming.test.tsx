import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import ResultRenderer from "../components/results/ResultRenderer";
import { ResultContextSummary } from "../components/ResultEnvelope";
import { makeResponse } from "./resultRenderer/helpers";

it("scopes team colors to the result and shows the data cutoff and limitations", () => {
  const data = makeResponse();
  data.result.metadata = {
    team_context: {
      team_id: 1610612738,
      team_abbr: "BOS",
      team_name: "Celtics",
    },
    data_scope: {
      kind: "qualified_snapshot",
      through: "2026-12-03",
      full_season: false,
      live: false,
    },
  };
  data.result.sections.summary = [{ team_name: "Celtics", games: 3 }];
  data.notes = ["Full team turnover counts lack qualified coverage."];
  render(
    <ResultRenderer
      data={data}
      resultContext={<ResultContextSummary data={data} />}
    />,
  );
  expect(screen.getByLabelText("Query result")).toHaveAttribute(
    "data-team-theme",
    "BOS",
  );
  expect(screen.getByText("2026-12-03")).toBeVisible();
  expect(screen.getByText(data.notes[0])).toBeVisible();
});
