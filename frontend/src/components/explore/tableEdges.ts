type Range = { left: number; right: number };

// An exposed first digit of e.g. 6.7 can easily be read as 6. Advance
// to the next complete column. At large text sizes a column can itself
// be wider than the viewport. Keep that one freely scrollable.
export function tableEdges(cells: Range[], pin: number, width: number) {
  const space = width - pin;
  const fully = cells.filter((c) => c.left >= pin - 1 && c.right <= width + 1);
  const before = cells.findLast((c) => c.left < pin - 1);
  const after = cells.find((c) => c.right > width + 1);
  const start = fully[0]?.left ?? pin;
  const end = fully.at(-1)?.right ?? width;
  const step = Math.max(36, space - 36);
  // A short GP column can leave most of a wider value exposed.
  // Hide that fragment even if it takes up over half the free width.
  const fits = (c?: Range) => c && c.right - c.left <= space + 1;
  return {
    start: start - pin > 1 && fits(before) ? start : pin,
    end: width - end > 1 && fits(after) ? end : width,
    previous:
      before && before.right < width - 1
        ? Math.max(before.right - width, -step)
        : -step,
    next: after && after.left > pin + 1 ? after.left - pin : step,
  };
}
