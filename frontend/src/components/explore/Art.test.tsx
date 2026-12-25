import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { assetKeys, candidates, exportArt, sampleTeam } from "./artwork";
import Art, { HeroArt } from "./Art";

vi.mock("./artFiles", () => ({
  files: {
    "../../assets/players/1-BOS.png": "/assets/jersey.png",
    "../../assets/players/1.webp": "/assets/neutral.webp",
    "../../assets/players/thumbs/1.png": "/assets/small.png",
    "../../assets/teams/BOS.webp": "/assets/club.webp",
  },
}));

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
  expect(assetKeys("portrait", "MIN / NYK", 1)).toEqual(["players/1"]);
  expect(assetKeys("portrait", "BOS", -2)).toEqual([]);
  expect(assetKeys("mark", "../BOS")).toEqual([]);
  expect(candidates({}, assetKeys("mark", "BOS"))).toEqual([]);
});

it("loads only indexed files, with separate crest and portrait failure paths", async () => {
  const { container } = render(<HeroArt person={1} team="bos" />);
  const portrait = () => container.querySelector<HTMLImageElement>(".portrait");
  const mark = () =>
    container.querySelector<HTMLImageElement>(".teamWatermark");
  await waitFor(() =>
    expect(portrait()).toHaveAttribute("src", "/assets/jersey.png"),
  );
  expect(mark()).toHaveAttribute("src", "/assets/club.webp");
  fireEvent.error(portrait()!);
  expect(portrait()).toHaveAttribute("src", "/assets/neutral.webp");
  fireEvent.error(portrait()!);
  expect(portrait()).toBeNull();
  expect(mark()).toBeInTheDocument();
  fireEvent.error(mark()!);
  expect(mark()).toBeNull();
  expect(screen.queryByText("BOS")).not.toBeInTheDocument();
});

it("uses small lazy photos in rows and will not export substituted images", async () => {
  render(<Art kind="thumbnail" team="BOS" person={1} label="Player" />);
  const img = await screen.findByRole<HTMLImageElement>("img");
  expect(img).toHaveAttribute("loading", "lazy");
  expect(img).toHaveAttribute("src", "/assets/small.png");
  Object.defineProperties(img, {
    naturalWidth: { value: 1 },
    naturalHeight: { value: 1 },
    complete: { value: true },
  });
  img.src = "https://example.invalid/file.png";
  expect(exportArt(img)).toBeUndefined();
  img.src = "/assets/other.png";
  expect(exportArt(img)).toBeUndefined();
  img.src = "/assets/small.png";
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
