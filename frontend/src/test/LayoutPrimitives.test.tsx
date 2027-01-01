import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  Badge,
  Card,
  ResultEnvelopeShell,
  SectionHeader,
  Skeleton,
  SkeletonBlock,
  SkeletonText,
  Stat,
  StatBlock,
  Avatar,
  TeamBadge,
} from "../design-system";

const originalMatchMedia = window.matchMedia;

function mockReducedMotion(matches: boolean) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: query === "(prefers-reduced-motion: reduce)" ? matches : false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}

afterEach(() => {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: originalMatchMedia,
  });
});

describe("layout primitives", () => {
  it("renders card content with a custom semantic element", () => {
    render(
      <Card as="section" aria-label="Result panel" depth="elevated">
        Result content
      </Card>,
    );

    expect(
      screen.getByRole("region", { name: "Result panel" }),
    ).toHaveTextContent("Result content");
  });

  it("renders section title, count, eyebrow, and actions", () => {
    render(
      <SectionHeader
        eyebrow="Results"
        title="Leaderboard"
        count="2 entries"
        actions={<button type="button">Export</button>}
      />,
    );

    expect(screen.getByText("Results")).toBeInTheDocument();
    expect(screen.getByText("Leaderboard")).toBeInTheDocument();
    expect(screen.getByText("2 entries")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export" })).toBeInTheDocument();
  });

  it("renders result envelope slots without owning response semantics", () => {
    render(
      <ResultEnvelopeShell
        meta={<span>Success</span>}
        query={<span>jokic points</span>}
        context={<span>Player Jokic</span>}
        notices={<span>Data note</span>}
        alternates={<button type="button">Try another query</button>}
      />,
    );

    expect(screen.getByText("Success")).toBeInTheDocument();
    expect(screen.getByText("jokic points")).toBeInTheDocument();
    expect(screen.getByText("Player Jokic")).toBeInTheDocument();
    expect(screen.getByText("Data note")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Try another query" }),
    ).toBeInTheDocument();
  });

  it("renders badge variants and stat values", () => {
    render(
      <>
        <Badge variant="success" uppercase>
          fresh
        </Badge>
        <Stat label="PTS" value="26.4" context="per game" semantic="accent" />
        <StatBlock
          stats={[
            { label: "REB", value: "12.1" },
            { label: "AST", value: "8.9" },
          ]}
          columns={2}
        />
      </>,
    );

    expect(screen.getByText("fresh")).toBeInTheDocument();
    expect(screen.getByText("PTS")).toHaveAttribute("title", "Points");
    expect(screen.getByText("PTS")).toHaveAccessibleName("PTS: Points");
    expect(screen.getByText("26.4")).toBeInTheDocument();
    expect(screen.getByText("per game")).toBeInTheDocument();
    expect(screen.getByText("REB")).toHaveAttribute("title", "Rebounds");
    expect(screen.getByText("12.1")).toBeInTheDocument();
  });

  it("allows explicit stat help without changing visible labels", () => {
    render(<Stat label="CUSTOM" value="12" help="Custom supplied metric" />);

    expect(screen.getByText("CUSTOM")).toHaveAccessibleName(
      "CUSTOM: Custom supplied metric",
    );
    expect(screen.getByText("CUSTOM")).toHaveAttribute(
      "title",
      "Custom supplied metric",
    );
    expect(screen.getByText("12")).toBeInTheDocument();
  });

  it("applies opt-in stat value motion when motion is allowed", () => {
    mockReducedMotion(false);

    render(<Stat label="PTS" value="26.4" size="hero" animateValue />);

    expect(screen.getByText("26.4")).toHaveAttribute("data-motion", "value");
  });

  it("keeps opt-in stat value motion still under reduced motion", () => {
    mockReducedMotion(true);

    render(<Stat label="PTS" value="26.4" size="hero" animateValue />);

    expect(screen.getByText("26.4")).toHaveAttribute("data-motion", "reduced");
  });

  it("renders skeleton shapes, text, and blocks", () => {
    const { container } = render(
      <>
        <Skeleton width="50%" height="20px" />
        <SkeletonText aria-label="Loading text" lines={2} width="80%" />
        <SkeletonBlock aria-label="Loading table" rows={2} />
      </>,
    );

    expect(container.querySelectorAll("[aria-hidden='true']").length).toBe(10);
    expect(screen.getByLabelText("Loading text")).toBeInTheDocument();
    expect(screen.getByLabelText("Loading table")).toBeInTheDocument();
  });

  it("renders avatar and team badge fallbacks with accessible labels", () => {
    render(
      <>
        <Avatar name="Nikola Jokic" />
        <Avatar name="Unavailable Player" unavailable />
        <TeamBadge abbreviation="DEN" name="Denver Nuggets" />
      </>,
    );

    expect(screen.getByLabelText("Nikola Jokic avatar")).toHaveTextContent(
      "NJ",
    );
    expect(
      screen.getByLabelText("Unavailable Player avatar unavailable"),
    ).toHaveTextContent("UP");
    expect(screen.getByLabelText("Denver Nuggets (DEN)")).toHaveTextContent(
      "DEN",
    );
    expect(screen.getByLabelText("Denver Nuggets (DEN)")).toHaveAttribute(
      "role",
      "img",
    );
  });

  it("falls back to initials when an avatar image cannot load", () => {
    const { container } = render(
      <Avatar name="Nikola Jokic" imageUrl="https://example.test/jokic.png" />,
    );

    const img = container.querySelector("img");
    expect(img).toHaveAttribute("src", "https://example.test/jokic.png");

    fireEvent.error(img as HTMLImageElement);

    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByLabelText("Nikola Jokic avatar")).toHaveTextContent(
      "NJ",
    );
  });

  it("falls back to abbreviation when a team logo cannot load", () => {
    const { container } = render(
      <TeamBadge
        abbreviation="DEN"
        name="Denver Nuggets"
        logoUrl="https://example.test/nuggets.svg"
      />,
    );

    const img = container.querySelector("img");
    expect(img).toHaveAttribute("src", "https://example.test/nuggets.svg");

    fireEvent.error(img as HTMLImageElement);

    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByLabelText("Denver Nuggets (DEN)")).toHaveTextContent(
      "DEN",
    );
  });
});
