import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DataTable as PrimitiveDataTable } from "../design-system";

describe("DataTable", () => {
  it("renders the design-system table without NBA-specific formatting", () => {
    const rows = [{ raw_header: 0.523 }];
    render(
      <PrimitiveDataTable
        rows={rows}
        columns={[
          {
            key: "raw_header",
            header: "raw_header",
            render: (row) => row.raw_header,
          },
        ]}
      />,
    );

    expect(screen.getByText("raw_header")).toBeInTheDocument();
    expect(screen.getByText("0.523")).toBeInTheDocument();
    expect(screen.queryByText("52.3%")).not.toBeInTheDocument();
  });

  it("makes the scroll region keyboard focusable and accessible", () => {
    render(
      <PrimitiveDataTable
        ariaLabel="Player game log"
        rows={[{ points: 31 }]}
        columns={[
          {
            key: "points",
            header: "PTS",
            render: (row) => row.points,
          },
        ]}
      />,
    );

    expect(
      screen.getByRole("region", { name: "Player game log" }),
    ).toHaveAttribute("tabindex", "0");
  });
});
