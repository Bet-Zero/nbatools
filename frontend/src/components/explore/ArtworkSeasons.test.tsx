import { sharedArt } from "./artwork";
import { fireEvent, render } from "@testing-library/react";
import { beforeAll, expect, it, vi } from "vitest";
import type { GameResult } from "../../api/search";
import { exportArt, readyArt } from "../../lib/artwork";
import { prepareArtwork } from "../../lib/exportArtwork";
import { newRequest } from "../../lib/search";
import Art from "./Art";
import { planSplit } from "./presentation";
import SplitHeadline from "./SplitHeadline";

vi.hoisted(() => {
  const origin = "http://127.0.0.1:5190";
  vi.stubEnv("VITE_ARTWORK", origin);
  const assets = [0, 1, 2, 3].map((player) => {
    const url =
      origin +
      "/nbatools-artwork/v1/images/" +
      String(player).repeat(64) +
      ".webp";
    return {
      player,
      team: 1610612755,
      club: "PHI",
      season: "2026-27",
      card: url,
      thumb: url,
      export: true,
    };
  });
  vi.stubGlobal("fetch", async () => Response.json({ version: 1, assets }));
});

beforeAll(async () => {
  await readyArt();
});

it.each(["Classic", "Context", "Comparison", "Minimal"])(
  "identifies the split subject, not the condition player, in %s",
  (card) => {
    const request = {
      ...newRequest(),
      season: "2025-26",
      player_ids: [1],
      rank: null,
      steps: [{ player_id: 2, state: "without" }, { wl: "W" }],
    };
    const row = {
      player_id: 1,
      player_name: "Lee Chase",
      team_abbrs: ["PHI"],
      value: 20,
      sample: { performances: 2 },
    };
    const result = {
      request,
      rows: [row],
      notes: [],
      identities: { players: [{ id: 2, name: "Jay Blue" }] },
      counterpart: {
        request: {
          ...request,
          steps: [{ player_id: 2, state: "with" }, { wl: "W" }],
        },
        rows: [row],
        notes: [],
      },
    } as unknown as GameResult;
    const { container } = render(
      <SplitHeadline plan={planSplit(result)} card={card} />,
    );
    const image = container.querySelector(".portrait");
    expect(image).toHaveAttribute("data-local-art", "1/PHI/2026-27/card");
    expect(image).toHaveAttribute("data-art-match", "representative");
    expect(image).toHaveAttribute("data-art-season", "2026-27");
    expect(image).toHaveAttribute(
      "title",
      expect.stringContaining("Representative PHI"),
    );
    expect(container.querySelector(".teamWatermark")).toHaveAttribute(
      "data-local-art",
      "0/PHI/2026-27/card",
    );
  },
);

it("never extends an exact photo's export permission to another season, even for offscreen cells", async () => {
  const subject = { person: 1, team: "PHI", season: "2025-26" };
  const { container, rerender } = render(<Art kind="portrait" {...subject} />);
  const img = container.querySelector("img")!;
  Object.defineProperties(img, {
    naturalWidth: { value: 12 },
    naturalHeight: { value: 12 },
    complete: { value: true },
  });
  const canvas = vi
    .spyOn(HTMLCanvasElement.prototype, "getContext")
    .mockReturnValue(null);
  try {
    expect(exportArt(img)).toBeUndefined();
    expect(
      (
        await prepareArtwork(null, [
          { ...subject, kind: "thumbnail", column: "player" },
        ])
      ).size,
    ).toBe(0);
    expect(canvas).not.toHaveBeenCalled();
    rerender(<Art kind="portrait" {...subject} season="2026-27" />);
    expect(img).toHaveAttribute("data-art-match", "exact");
    expect(img).not.toHaveAttribute("title");
    exportArt(img);
    expect(canvas).toHaveBeenCalledOnce();
  } finally {
    canvas.mockRestore();
  }
});

it("falls back to the eligible club mark when the borrowed thumbnail fails", () => {
  const { container } = render(
    <Art kind="thumbnail" person={3} team="PHI" season="2024-25" />,
  );
  const thumb = () => container.querySelector("img")!;
  expect(thumb()).toHaveAttribute("data-local-art", "3/PHI/2026-27/thumb");
  fireEvent.error(thumb());
  expect(thumb()).toHaveAttribute("data-local-art", "0/PHI/2026-27/thumb");
});

it("keeps a multi-season portrait representative even when the last season matches an exportable collection", async () => {
  const subject = {
    person: 1,
    team: "PHI",
    season: "2026-27",
    since: "2024-25",
  };
  const { container } = render(<Art kind="portrait" {...subject} />);
  const img = container.querySelector("img")!;
  expect(img).toHaveAttribute("data-art-match", "representative");
  expect(exportArt(img)).toBeUndefined();
  expect(
    (
      await prepareArtwork(null, [
        { ...subject, kind: "thumbnail", column: "player" },
      ])
    ).size,
  ).toBe(0);
});

it("carries one person through a team change without borrowing a badge or city from one row", () => {
  const a = {
    art: { person: 43, team: "NYK", teamId: 1610612752, season: "2023-24" },
  };
  const b = {
    art: { person: 43, team: "BOS", teamId: 1610612738, season: "2024-25" },
  };
  expect(sharedArt([a, b])).toEqual({ person: 43 });
  expect(sharedArt([a, { art: { person: 43 } }, a])).toEqual({ person: 43 });
  expect(sharedArt([a, { art: { ...a.art, person: 44 } }])).toEqual({});
  expect(sharedArt([])).toEqual({});
});
it("preserves the full confirmed club span independent of sample order", () => {
  const first = {
    art: {
      person: 43,
      team: "IND",
      teamId: 1610612754,
      season: "2024-25",
      since: "2023-24",
    },
  };
  const second = {
    art: { person: 43, team: "IND", teamId: 1610612754, season: "2025-26" },
  };
  for (const rows of [
    [first, second],
    [second, first],
  ])
    expect(sharedArt(rows)).toEqual({ ...second.art, since: "2023-24" });
});
