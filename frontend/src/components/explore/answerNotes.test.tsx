import { Coverage } from "../../hooks/coverage";
import type { FreshnessResponse } from "../../api/types";
import { ranking } from "../../test/rankSamples";
import { annotation, validNotes, combineNotes, notice } from "../../api/notes";
import { render } from "@testing-library/react";
import { expect, it } from "vitest";
import { pair } from "../../test/answerSamples";
import { GameHeadline } from "../results/patterns/GameAnswer";
import StudyHeadline from "./StudyHeadline";
import { copyCard } from "./snapshot";
import { answerFor } from "./answer";

it.each(["game", "study"] as const)(
  "does not classify %s explanations from the words used",
  (side) => {
    const source = pair()[side];
    const renderCard = () => {
      const { container, unmount } = render(
        "view" in source ? (
          <StudyHeadline result={source} wording="Comparison" />
        ) : (
          <GameHeadline result={source} />
        ),
      );
      const text = copyCard(container).textContent;
      unmount();
      return text;
    };
    const original = renderCard();
    source.notes = [
      "This is a new description of a period",
      "An alternative way of saying the same thing",
      "Use head to head instead",
    ];
    Object.assign(source, {
      note_info: [
        { code: "regulation" },
        { code: "roles" },
        { code: "separate_samples" },
      ],
    });
    expect(answerFor(source).notices).toEqual([]);
    expect(renderCard()).toBe(original);
    // Familiar words without a matching code cannot dismiss a new warning.
    source.notes = ["Roles use trusted starters on each game date."];
    Object.assign(source, { note_info: [{ code: "new_evidence" }] });
    expect(answerFor(source).notices).toEqual(source.notes);
    source.notes.unshift("Other record");
    expect(answerFor(source).notices).toEqual(source.notes);
  },
);

it("keeps novel and legacy disclosures opaque and cannot turn the words into proof", () => {
  const source = pair().game;
  delete source.note_info;
  source.notes = [
    "Excluded 1 row with unresolved appearances or conditions.",
    "An independent coverage warning.",
  ];
  const before = answerFor(source);
  expect(before.notices).toEqual(source.notes);
  expect(notice(source, "excluded_conditions")).toBeUndefined();
  source.note_info = [null, { code: "warning" }];
  const after = answerFor(source);
  expect(after.measures.map((c) => c.key)).toEqual(
    before.measures.map((c) => c.key),
  );
  expect(after.layout).toEqual(before.layout);
  expect(after.notices).toEqual(before.notices);
});

it("merges follow-up and page annotations with their own text, keeping uncoded and disputed explanations visible", () => {
  const first = {
    notes: ["One", "Two", "Three"],
    note_info: [{ code: "separate_samples" }, { code: "history" }, null],
  };
  const last = {
    notes: ["Two", "Four", "One"],
    note_info: [{ code: "history" }, { code: "roles" }, { code: "warning" }],
  };
  const result = combineNotes(first, last);
  expect(result.notes).toEqual(["One", "Two", "Three", "Four"]);
  expect(notice(result, "roles")).toBe("Four");
  expect(notice(result, "history")).toBe("Two");
  expect(annotation(result, "One")).toBeUndefined();
  expect(annotation(result, "Three")).toBeUndefined();
  expect(validNotes(result.notes, result.note_info)).toBe(true);
  const older = {
    ...first,
    ...combineNotes({ notes: ["One", "Two", "Three"] }),
  };
  expect(older.note_info).toBeUndefined();
  expect(annotation(older, "One")).toBeUndefined();
  expect(validNotes(["One"], undefined)).toBe(true);
  expect(validNotes(["One"], [null])).toBe(true);
  expect(validNotes(["One"], result.note_info)).toBe(false);
  for (const code of [null, {}, false])
    expect(validNotes(["One"], [{ code }])).toBe(false);
  for (const count of [-1, 0.5, "2"])
    expect(validNotes(["One"], [{ code: "excluded_conditions", count }])).toBe(
      false,
    );
});

it("does not lose new or uncoded warnings on older individual game rankings", () => {
  const [game] = ranking("game");
  game.request = {
    ...game.request,
    player_ids: [203],
    group_by: ["game"],
    rank: null,
    calculation: "average",
  };
  game.rows = [game.rows[0]];
  game.has_more = false;
  game.group_count = 1;
  game.notes = [
    "This game was later corrected.",
    "Check the credited players.",
  ];
  game.note_info = [{ code: "future_rule" }, null];
  const c = render(<GameHeadline result={game} />).container;
  for (const surface of [c, copyCard(c)])
    for (const line of game.notes)
      expect(surface.textContent!.split(line)).toHaveLength(2);
});

it("requires named exclusions to be a complete, distinct attribution of the stated count", () => {
  const value = {
    code: "excluded_context",
    count: 2,
    by_subject: [
      [1, 0],
      [4, 2],
    ] as [number, number][],
  };
  const source = { notes: ["context"], note_info: [value] };
  expect(validNotes(source.notes, source.note_info)).toBe(true);
  expect(combineNotes(source, structuredClone(source)).note_info).toEqual([
    value,
  ]);
  const changed = structuredClone(source);
  changed.note_info[0].by_subject = [
    [1, 1],
    [4, 1],
  ];
  expect(combineNotes(source, changed).note_info).toEqual([null]);
  for (const by_subject of [
    [],
    {},
    [null],
    [[1, 2], [2]],
    [
      [1, 1],
      [1, 1],
    ],
    [
      [0, 1],
      [2, 1],
    ],
    [
      [2, 0.5],
      [3, 1.5],
    ],
    [
      [1, 1],
      [2, 3],
    ],
  ]) {
    expect(validNotes(source.notes, [{ ...value, by_subject }])).toBe(false);
  }
});

it("scopes a reported leader next to the rank only when this population has a coverage warning", () => {
  const stale = {
    active_generation: "snapshot",
    missing_due_game_ids: ["g1", "g2"],
    status: "stale",
    seasons: [
      { season: "2025-26", season_type: "Regular Season", status: "stale" },
    ],
  } as FreshnessResponse;
  for (const r of ranking()) {
    const card =
      "view" in r ? (
        <StudyHeadline result={r} wording="" />
      ) : (
        <GameHeadline result={r} />
      );
    const view = (season: string) => (
      <Coverage.Provider
        value={{ ...stale, seasons: [{ ...stale.seasons[0], season }] }}
      >
        {card}
      </Coverage.Provider>
    );
    const { container, rerender } = render(view("2025-26"));
    for (const el of [container, copyCard(container)])
      expect(el.querySelector(".hero")).toHaveTextContent(
        /recorded games only/i,
      );
    rerender(view("2026-27"));
    expect(container).not.toHaveTextContent(/recorded games only/i);
  }
});
