import { GameLog } from "./Games";
import { BoxRoster } from "./BoxRoster";
import { entityChoices } from "./suggestions";
import type { GameBox } from "../../api/client";
import type { Game, GameResult } from "../../api/search";
import { newRequest } from "../../lib/search";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { sampleTeam, exportArt } from "./artwork";
import Art, { HeroArt } from "./Art";

const { url } = vi.hoisted(() => {
  const origin = "http://127.0.0.1:5190";
  const url = (id: number) =>
    origin + "/nbatools-artwork/v1/images/" + String(id).repeat(64) + ".webp";
  vi.stubEnv("VITE_ARTWORK", origin);
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(
          JSON.stringify({
            version: 1,
            assets: [
              {
                player: 1,
                team: 2,
                club: "BOS",
                season: "*",
                card: url(1),
                thumb: url(5),
                export: true,
              },
              {
                player: 1,
                team: 0,
                club: "",
                season: "*",
                card: url(2),
                thumb: url(3),
                export: true,
              },
              {
                player: 0,
                team: 2,
                club: "BOS",
                season: "*",
                card: url(4),
                thumb: url(6),
                export: true,
              },
            ],
          }),
        ),
    ),
  );
  return { url };
});
it("never guesses a jersey or crest for multiple clubs or uncertain team coverage", () => {
  const rows = (...clubs: (string[] | undefined)[]) =>
    clubs.map((team_abbrs) => ({ row: { team_abbrs } }));
  expect(sampleTeam(rows(["PHI"], ["PHI"]))).toBe("PHI");
  for (const sample of [
    rows(["MIN", "NYK"]),
    rows(["MIN"], ["NYK"]),
    rows(["MIN"], undefined),
  ])
    expect(sampleTeam(sample)).toBeUndefined();
});

it("loads only indexed files, with separate crest and portrait failure paths", async () => {
  const { container } = render(<HeroArt person={1} team="bos" />);
  const portrait = () => container.querySelector<HTMLImageElement>(".portrait");
  const mark = () =>
    container.querySelector<HTMLImageElement>(".teamWatermark");
  await waitFor(() => expect(portrait()).toHaveAttribute("src", url(1)));
  expect(mark()).toHaveAttribute("src", url(4));
  const crest = render(<Art team="bos" large label="Boston" />);
  const club = () => crest.container.querySelector("img");
  expect(club()).toHaveAttribute("src", url(4));
  expect(club()).toHaveAttribute("loading", "eager");
  fireEvent.error(portrait()!);
  expect(portrait()).toHaveAttribute("src", url(2));
  fireEvent.error(portrait()!);
  expect(portrait()).toBeNull();
  expect(mark()).toBeInTheDocument();
  fireEvent.error(mark()!);
  expect(mark()).toBeNull();
  expect(club()).toHaveAttribute("src", url(6));
  expect(club()).toHaveAttribute("alt", "Boston");
  expect(screen.queryByText("BOS")).not.toBeInTheDocument();
});

it("uses small lazy photos in rows and will not export substituted images", async () => {
  render(<Art kind="thumbnail" person={1} label="Player" />);
  const img = await screen.findByRole<HTMLImageElement>("img");
  expect(img).toHaveAttribute("loading", "lazy");
  expect(img).toHaveAttribute("src", url(3));
  Object.defineProperties(img, {
    naturalWidth: { value: 1 },
    naturalHeight: { value: 1 },
    complete: { value: true },
  });
  img.src = "https://example.invalid/file.png";
  expect(exportArt(img)).toBeUndefined();
  img.src = "/assets/other.png";
  expect(exportArt(img)).toBeUndefined();
  img.src = url(3);
  Object.defineProperty(img, "currentSrc", {
    value: "https://example.invalid/other.png",
  });
  expect(exportArt(img)).toBeUndefined();
});

it("creates a bounded neutral uniform for a multi-team player, never a giant code, arbitrary graphic or jersey number", () => {
  const { container } = render(
    <HeroArt person={55} name="Jay Test Jr." team="MIN / NYK" />,
  );
  const kit = container.querySelector<HTMLImageElement>("img.uniform")!;
  expect(kit.dataset.initials).toBe("JT");
  expect(kit.dataset.team).toBeUndefined();
  expect(exportArt(kit)).toBe(kit.src);
  kit.src = "data:image/svg+xml," + encodeURIComponent("<svg/>");
  expect(exportArt(kit)).toBeUndefined();
});

it("uses the opponent mark in game logs and the player's actual side in the box", async () => {
  const g = {
    game_id: "00001",
    game_date: "2025-10-20",
    team_id: 7,
    opponent_team_id: 2,
    team_abbr: "DEN",
    opponent_team_abbr: "BOS",
    wl: "W",
    venue: "home",
    pts: 26,
    ast: 8,
    reb: 5,
    stats: { team_pts: 110, opp_pts: 95, margin: 15 },
  } as Game;
  const team = {
    id: 2,
    abbr: "BOS",
    venue: "away",
    stats: { pts: 95 },
    players: [
      {
        id: 1,
        name: "Kai Reed",
        role: "starter",
        participation: "played",
        stats: { pts: 23 },
      },
    ],
  } as unknown as GameBox["teams"][number];
  const { container } = render(
    <>
      <GameLog
        games={[g]}
        result={{ request: newRequest() } as GameResult}
        metric="pts"
        hide={() => {}}
      />
      <BoxRoster g={g} t={team} tab="Traditional" season="2025-26" />
    </>,
  );
  await waitFor(() =>
    expect(container.querySelector("td img")).toHaveAttribute("src", url(6)),
  );
  expect(container.querySelector(".roster th img")).toHaveAttribute(
    "src",
    url(5),
  );
  expect(screen.getByText("23")).toBeVisible();
  expect(screen.getByText("Kai Reed")).toBeVisible();
});

it("preserves player ID in suggestions without guessing across multiple clubs", () => {
  const dir = {
    generation: "fixture",
    players: [{ id: 1, name: "Kai Reed", clubs: ["BOS", "DEN"] }],
    teams: [{ id: 2, name: "Boston", abbr: "BOS" }],
  };
  const [choice] = entityChoices("Kai", 3, dir, "2025-26");
  expect(choice.art).toEqual({ person: 1, team: undefined, season: "2025-26" });
  expect(choice.text).toBe("Kai Reed");
  expect(entityChoices("BOS", 3, dir, "2025-26")[0].art).toEqual({
    teamId: 2,
    team: "BOS",
    season: "2025-26",
  });
});
