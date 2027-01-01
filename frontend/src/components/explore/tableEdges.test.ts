import { expect, it } from "vitest";
import { tableEdges } from "./tableEdges";
it("leaves a cropped digit out of the visible edge and brings the whole column in on the next step", () => {
  const cells = [
    { left: 0, right: 158 },
    { left: 158, right: 206 },
    { left: 206, right: 254 },
    { left: 254, right: 302 },
    { left: 302, right: 370 },
    { left: 370, right: 469 },
    { left: 469, right: 566 },
  ];
  const edges = tableEdges(cells, 158, 347);
  expect(edges.end).toBe(302);
  expect(edges.next).toBe(144);
  expect(edges.start).toBe(158);
  const end = tableEdges(
    cells.map(({ left, right }) => ({ left: left - 219, right: right - 219 })),
    158,
    347,
  );
  expect(end.end).toBe(347);
  expect(end.previous).toBeLessThan(0);
});
it("keeps a wide value readable at high zoom, even when none fits entirely", () => {
  const { start, end, next } = tableEdges(
    [
      { left: -12, right: 161 },
      { left: 161, right: 339 },
    ],
    120,
    219,
  );
  expect([start, end]).toEqual([120, 219]);
  expect(next).toBeGreaterThan(0);
});
it("handles a frozen name and two edge fragments beside a whole stat", () => {
  const edges = tableEdges(
    [
      { left: 0, right: 112 },
      { left: 72, right: 135 },
      { left: 135, right: 195 },
      { left: 195, right: 250 },
    ],
    112,
    224,
  );
  expect([edges.start, edges.end]).toEqual([135, 195]);
});

it("never leaves most of the next figure looking complete beside a visible games column", () => {
  const cells = [
    { left: 0, right: 30 },
    { left: 30, right: 162 },
    { left: 162, right: 221 },
    { left: 221, right: 339 },
  ];
  const initial = tableEdges(cells, 162, 292);
  expect(initial.end).toBe(221);
  const whole = tableEdges(
    cells.map((c) => ({ left: c.left - 47, right: c.right - 47 })),
    132,
    292,
  );
  expect(whole.start).toBe(174);
  expect(whole.end).toBe(292);
});
