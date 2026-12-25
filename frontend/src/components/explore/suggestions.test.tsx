import {
  act,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import QueryBar from "../QueryBar";
import { EXAMPLES } from "./examples";
import { entityChoices, suggestionScope, useSuggestions } from "./suggestions";

const data = {
  generation: "A",
  players: [
    { id: 1, name: "Will Lee", clubs: ["CHI"] },
    { id: 2, name: "Jamal Lee", clubs: ["BOS"] },
    { id: 3, name: "John Lee", clubs: ["BOS"] },
    { id: 4, name: "Luis Peña Jr.", clubs: ["DET"] },
    { id: 5, name: "John Davis", clubs: ["BOS"] },
    { id: 6, name: "John Davis", clubs: ["CHI"] },
    { id: 7, name: "Mark Smith", clubs: ["BOS"] },
  ],
  teams: [{ id: 99, name: "Boston Celtics", abbr: "BOS" }],
};
it("follows the Detroit season rollover, playoffs and explicit years", () => {
  const winter = new Date("2026-11-01T17:00:00Z");
  expect(suggestionScope("PPG last season", winter).season).toBe("2025-26");
  expect(suggestionScope("PPG in the postseason", winter)).toEqual({
    season: "2025-26",
    competition: "Playoffs",
  });
  expect(suggestionScope("PPG in this season's playoffs", winter).season).toBe(
    "2026-27",
  );
  expect(
    suggestionScope("in the playoffs", new Date("2026-04-01T03:59Z")).season,
  ).toBe("2024-25");
  expect(
    suggestionScope("in the playoffs", new Date("2026-04-01T04:00Z")).season,
  ).toBe("2025-26");
  expect(suggestionScope("last year on 2020-10-11").season).toBe("2019-20");
  expect(suggestionScope("in 2023–24").season).toBe("2023-24");
  expect(suggestionScope("in 2023").season).toBe("2022-23");
});
it("completes only the selected name including a preceding initial and trailing letters", () => {
  const q = "PPG w/o Luis Pena in 2025–26";
  const [c] = entityChoices(q, q.indexOf("na in"), data, "2025-26");
  expect(c.text).toBe("PPG w/o Luis Peña Jr. in 2025–26");
  expect(c.caret).toBe(c.text.indexOf(" in"));
  expect(entityChoices("w/o Pe", 6, data, "2025-26")[0].text).toBe(
    "w/o Luis Peña Jr.",
  );
  expect(entityChoices("J. Le", 5, data, "2025-26").map((o) => o.text)).toEqual(
    ["Jamal Lee", "John Lee"],
  );
  expect(entityChoices("bos", 3, data, "2025-26")[0].text).toBe(
    "Boston Celtics",
  );
});
it("does not replace a different player or constrain a player to the opposing team", () => {
  const q = "Mark Smith vs J. Lee APG in BOS wins";
  const answer = entityChoices(q, q.length, data, "2025-26", {
    mention: "lee",
  });
  expect(answer.map((o) => o.text)).toEqual([
    "Mark Smith vs Jamal Lee APG in BOS wins",
    "Mark Smith vs John Lee APG in BOS wins",
  ]);
  expect(
    entityChoices("Lee vs BOS", 0, data, "2025-26", { mention: "lee" }),
  ).toHaveLength(3);
  expect(
    entityChoices("Lee vs Lee", 0, data, "2025-26", { mention: "lee" }),
  ).toHaveLength(0);
  const same = entityChoices("John Davis APG", 0, data, "2025-26", {
    mention: "john davis",
    useId: true,
  });
  expect(same.map((o) => o.text)).toEqual(["player #5 APG", "player #6 APG"]);
  expect(same[0].label).toContain("#5");
});
it("never runs a search from focus, filling, IME confirmation or Escape", async () => {
  const run = vi.fn();
  function Form() {
    const [q, write] = useState("");
    return (
      <QueryBar value={q} onChange={write} onSubmit={run} disabled={false} />
    );
  }
  render(<Form />);
  const input = screen.getByRole("combobox");
  fireEvent.focus(input);
  fireEvent.click(screen.getByRole("button", { name: "Fill " + EXAMPLES[0] }));
  expect(input).toHaveValue(EXAMPLES[0]);
  fireEvent.compositionStart(input);
  fireEvent.keyDown(input, { key: "Enter" });
  fireEvent.compositionEnd(input);
  fireEvent.keyDown(input, { key: "Enter", keyCode: 229 });
  fireEvent.keyDown(input, { key: "Escape" });
  expect(run).not.toHaveBeenCalled();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(run).toHaveBeenCalledExactlyOnceWith(EXAMPLES[0]);
  fireEvent.click(screen.getByRole("button", { name: "Clear query" }));
  await waitFor(() => expect(input).toHaveFocus());
  expect(input).toHaveValue("");
});

it("waits for a pause in a name and uses the final season, even when typing takes longer than the delay", async () => {
  const lookup = vi
    .spyOn(await import("../../api/client"), "seasonIdentities")
    .mockResolvedValue(data);
  vi.useFakeTimers();
  try {
    const { result, rerender } = renderHook(
      (text: string) => useSuggestions(text, text.length, true),
      { initialProps: "Ja" },
    );
    for (const fragment of ["Jam", "Jama", "Jamal", "2025-26 Jam"]) {
      await act(() => vi.advanceTimersByTimeAsync(190));
      rerender(fragment);
    }
    expect(lookup).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(380));
    expect(lookup).toHaveBeenCalledExactlyOnceWith("2025-26", "Regular Season");
    expect(result.current[0].name).toBe("Jamal Lee");
  } finally {
    vi.useRealTimers();
    lookup.mockRestore();
  }
});

it("reopens a newly returned clarification even after Escape on the same draft", async () => {
  const lookup = vi
    .spyOn(await import("../../api/client"), "seasonIdentities")
    .mockResolvedValue(data);
  const props = {
    value: "J. Lee in BOS wins in 2025–26",
    onChange: vi.fn(),
    onSubmit: vi.fn(),
    disabled: false,
  };
  const { rerender } = render(<QueryBar {...props} />);
  try {
    const input = screen.getByRole("combobox");
    fireEvent.focus(input);
    fireEvent.keyDown(input, { key: "Escape" });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(props.onSubmit).toHaveBeenCalledWith(props.value);
    rerender(<QueryBar {...props} ambiguity={{ mention: "lee" }} />);
    expect(await screen.findAllByRole("option")).toHaveLength(2);
    fireEvent.keyDown(input, { key: "ArrowDown" });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(props.onChange).toHaveBeenCalledWith(
      "Jamal Lee in BOS wins in 2025–26",
    );
    expect(props.onSubmit).toHaveBeenCalledTimes(1);
  } finally {
    lookup.mockRestore();
  }
});

it("offers changes to the requested measure using only this competition's directory", async () => {
  const lookup = vi
    .spyOn(await import("../../api/client"), "seasonIdentities")
    .mockResolvedValue({ ...data, split_options: { BOS: [7, 3] } });
  try {
    const { result, rerender } = renderHook(
      (q: string) => useSuggestions(q, q.length, true),
      { initialProps: "Jamal Lee APG in 2025-26" },
    );
    await waitFor(() => expect(result.current.length).toBeGreaterThan(5));
    const queries = () =>
      result.current.filter((c) => c.kind === "Question").map((c) => c.text);
    expect(queries()).toEqual(
      expect.arrayContaining(
        [
          "in wins",
          "in losses",
          "in the last 10 games",
          "at home",
          "on the road",
          "without Mark Smith",
          "with Mark Smith",
        ].map((t) => "Jamal Lee APG in 2025-26 " + t),
      ),
    );
    rerender("Boston Celtics 3P% in 2025-26 in wins");
    expect(queries()).toContain(
      "Boston Celtics 3P% in 2025-26 in wins on the road",
    );
    expect(
      queries().every(
        (q) => !q.includes("losses") && !q.includes("wins in wins"),
      ),
    ).toBe(true);
    rerender("2025-26 Luis Pena Jr. rebounds per game in l");
    expect(queries()).toEqual([
      "2025-26 Luis Pena Jr. rebounds per game in losses",
    ]);
    rerender("BOS record in 2025-26");
    expect(queries()).toContain("BOS record in 2025-26 with Mark Smith");
    expect(queries().some((q) => q.includes("wins"))).toBe(false);
    rerender("Lee PPG in 2025-26");
    expect(queries()).toEqual([]);
    expect(lookup).toHaveBeenCalledOnce();
  } finally {
    lookup.mockRestore();
  }
});

it("waits for an edit or click before looking up names in a restored draft", async () => {
  const lookup = vi
    .spyOn(await import("../../api/client"), "seasonIdentities")
    .mockResolvedValue(data);
  vi.useFakeTimers();
  try {
    render(
      <QueryBar
        value="Jamal Lee in 2025–26"
        onChange={vi.fn()}
        onSubmit={vi.fn()}
        disabled={false}
      />,
    );
    const input = screen.getByRole<HTMLTextAreaElement>("combobox");
    input.setSelectionRange(input.value.length, input.value.length);
    fireEvent.focus(input);
    fireEvent.select(input);
    await act(() => vi.advanceTimersByTimeAsync(800));
    expect(lookup).not.toHaveBeenCalled();
    fireEvent.click(input);
    await act(() => vi.advanceTimersByTimeAsync(400));
    expect(lookup).toHaveBeenCalledExactlyOnceWith("2025-26", "Regular Season");
  } finally {
    vi.useRealTimers();
    lookup.mockRestore();
  }
});

it("skips useless roster loads at the end of dated matchups but still completes a name at its caret", async () => {
  const lookup = vi
    .spyOn(await import("../../api/client"), "seasonIdentities")
    .mockResolvedValue(data);
  vi.useFakeTimers();
  try {
    const question = "Mark Smith PPG w/o Jama in 2025–26";
    const { result, rerender } = renderHook(
      ({ text, end = text.length }: { text: string; end?: number }) =>
        useSuggestions(text, end, true),
      {
        initialProps: { text: "Smith PPG in 2025–2" } as {
          text: string;
          end?: number;
        },
      },
    );
    for (const text of [
      question,
      "Celtics vs Bulls in 2024-25",
      "Compare Mark Smith and Jamal Lee PPG in 2025-26",
      "Compare Mark Smith and Jamal Lee APG",
      "Who averaged 20+ points against Chicago in 2025-26?",
      "APG without Mark Smith 2025",
      "Smith PPG in 202",
    ]) {
      await act(() => vi.advanceTimersByTimeAsync(500));
      rerender({ text });
    }
    await act(() => vi.advanceTimersByTimeAsync(500));
    expect(lookup).not.toHaveBeenCalled();
    rerender({ text: question, end: question.indexOf(" in 2025") });
    await act(() => vi.advanceTimersByTimeAsync(500));
    expect(lookup).toHaveBeenCalledExactlyOnceWith("2025-26", "Regular Season");
    expect(result.current[0].text).toBe(
      "Mark Smith PPG w/o Jamal Lee in 2025–26",
    );
    rerender({ text: "Mark Smith PPG in 2025-26" });
    expect(result.current.map((option) => option.text)).toContain(
      "Mark Smith PPG in 2025-26 in wins",
    );
    expect(lookup).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
    lookup.mockRestore();
  }
});

it("spends no roster request on a question with only ranking and stat words", async () => {
  const lookup = vi
    .spyOn(await import("../../api/client"), "seasonIdentities")
    .mockResolvedValue(data);
  vi.useFakeTimers();
  try {
    const { rerender } = renderHook(
      (text: string) => useSuggestions(text, text.length, true),
      { initialProps: "Who averaged" },
    );
    for (const words of [
      "How many players",
      "Top 10 FG% in 2025-26",
      "Who averaged the most points in wins this season",
      "PPG",
      "Who scored the most points against Bos",
    ]) {
      await act(() => vi.advanceTimersByTimeAsync(800));
      expect(lookup).not.toHaveBeenCalled();
      rerender(words);
    }
    await act(() => vi.advanceTimersByTimeAsync(800));
    expect(lookup).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
    lookup.mockRestore();
  }
});
