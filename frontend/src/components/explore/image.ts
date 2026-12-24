/** Make a self-contained image of the actual card and table at export width.
 * Only public answer elements are copied. No forms, links, menus or remote art.
 */
export type ImageColumn = { name: string; fixed?: boolean; featured?: boolean };
export type Grid = { columns: ImageColumn[]; rows: string[][] };
export type ImageScope = "Card" | "Table" | "Both";
function node<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  text?: string,
  cls?: string,
) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function chunk<T>(list: T[], size: number) {
  return Array.from({ length: Math.ceil(list.length / size) }, (_, i) =>
    list.slice(i * size, i * size + size),
  );
}
export function panels(grid: Grid, scope: ImageScope) {
  if (scope === "Card") return [{ columns: [], rows: [] }];
  const fixed = grid.columns.filter((c) => c.fixed);
  const groups = chunk(
    grid.columns.filter((c) => !c.fixed),
    4,
  );
  if (!groups.length) groups.push([]);
  return chunk(grid.rows, 16).flatMap((rows) =>
    groups.map((group) => {
      const columns = [...fixed, ...group];
      const positions = columns.map((c) => grid.columns.indexOf(c));
      return { columns, rows: rows.map((row) => positions.map((i) => row[i])) };
    }),
  );
}
function paint(root: HTMLElement) {
  // Computed declarations capture the selected theme, adaptive colors, font
  // metrics and column emphasis even if the recipient has different settings.
  for (const el of [root, ...root.querySelectorAll<HTMLElement>("*")]) {
    const css = getComputedStyle(el);
    const rules = [
      "display",
      "position",
      "isolation",
      "flex-direction",
      "flex",
      "grid-template-columns",
      "grid-column",
      "object-fit",
      "object-position",
      "box-sizing",
      "background-color",
      "background-image",
      "background-size",
      "color",
      "font",
      "font-size",
      "font-weight",
      "font-family",
      "font-variant-numeric",
      "text-transform",
      "text-align",
      "letter-spacing",
      "line-height",
      "white-space",
      "overflow",
      "overflow-wrap",
      "word-break",
      "padding",
      "margin",
      "border",
      "border-top",
      "border-bottom",
      "border-radius",
      "gap",
      "flex-wrap",
      "align-items",
      "justify-content",
      "border-spacing",
      "border-collapse",
      "table-layout",
      "min-height",
      "max-width",
      "vertical-align",
    ];
    if(el.matches("img"))rules.push("top","right","bottom","left","width","height","max-height","z-index");
    if (el.matches("table,.exportRoot")) rules.push("width");
    if (el.matches("th,td")) rules.push("height");
    if (el.matches(".hero")) {
      // Computed pseudo-elements are absent from serialized HTML.
      for (const pseudo of ["::before", "::after"]) {
        const style = getComputedStyle(el, pseudo);
        if (style.content === "none" || style.display === "none") continue;
        const decoration = node("span");
        for (const key of [
          "position",
          "top",
          "right",
          "bottom",
          "left",
          "width",
          "height",
          "z-index",
          "background-image",
          "background-size",
          "background-position",
          "border",
          "border-radius",
          "opacity",
          "mask-image",
          "transform",
          "box-sizing",
        ]) {
          const value = style.getPropertyValue(key);
          if (!value.includes("url(")) decoration.style.setProperty(key, value);
        }
        el.append(decoration);
      }
    }
    const values = rules.map((k) => [k, css.getPropertyValue(k)]);
    for (const [k, v] of values)
      if (!v.includes("url(")) el.style.setProperty(k, v);
  }
}
export async function snapshot(
  card: HTMLElement,
  grid: Grid,
  scope: ImageScope,
  context: string,
  number: number,
  total: number,
) {
  await document.fonts?.ready;
  const wrapper = node("div");
  wrapper.style.cssText =
    "position:fixed;left:-12000px;top:0;pointer-events:none;";
  const root = node("div", undefined, "explore exportRoot");
  root.style.width = (grid.columns.length > 5 ? 590 : 456) + "px";
  root.style.padding = "18px";
  root.style.backgroundColor = getComputedStyle(document.body).backgroundColor;
  root.style.setProperty(
    "--ink",
    getComputedStyle(card).getPropertyValue("--ink"),
  );
  wrapper.append(root);
  const brand = node("div", undefined, "spread");
  brand.append(node("b", "NBA Tools"), node("small", number + " / " + total));
  root.append(brand);
  if (scope !== "Table") {
    const copy = card.cloneNode(false) as HTMLElement;
    for (const child of [...card.children])
      if (child.matches(".hero,p,footer,.compareRows"))
        copy.append(child.cloneNode(true));
    copy
      .querySelectorAll(
        "button,form,input,img:not([src^='data:image/']),a,dialog,details,svg,textarea,select",
      )
      .forEach((n) => n.remove());
    copy.style.marginTop = "12px";
    root.append(copy);
  }
  const info = node("p", context);
  info.style.margin = "12px 0";
  root.append(info);
  if (scope !== "Card") {
    const table = node("table");
    table.style.tableLayout = "fixed";
    const header = table.createTHead().insertRow();
    grid.columns.forEach((c) => {
      const cell = node("th", c.name, c.featured ? "featured" : "");
      if (c.fixed) {
        const preferred: Record<string, number> = {
          "#": 38,
          GP: 44,
          Player: 160,
          Team: 146,
          Split: 128,
          Date: 92,
          Opponent: 81,
          Result: 92,
        };
        if (preferred[c.name]) cell.style.width = preferred[c.name] + "px";
      }
      header.append(cell);
    });
    const body = table.createTBody();
    for (const row of grid.rows) {
      const line = body.insertRow();
      row.forEach((value, i) =>
        line.append(
          node("td", value, grid.columns[i]?.featured ? "featured" : ""),
        ),
      );
    }
    for (const cell of table.querySelectorAll<HTMLElement>("td,th")) {
      if (
        ["Player", "Team", "Split"].includes(
          grid.columns[(cell as HTMLTableCellElement).cellIndex].name,
        )
      )
        cell.style.textAlign = "left";
      cell.style.whiteSpace = "normal";
      cell.style.overflowWrap = "anywhere";
      cell.style.fontSize = "13px";
      cell.style.padding = "5px";
    }
    root.append(table);
  }
  document.body.append(wrapper);
  try {
    paint(root);
    const width = root.offsetWidth,
      height = root.offsetHeight;
    if (height > 2600 || !height || root.scrollWidth > width + 1)
      throw Error(
        "This image does not fit. Select fewer columns or use a data file.",
      );
    const xml = new XMLSerializer().serializeToString(root);
    const svg =
      '<svg xmlns="http://www.w3.org/2000/svg" width="' +
      width +
      '" height="' +
      height +
      '"><foreignObject width="100%" height="100%">' +
      xml +
      "</foreignObject></svg>";
    const img = new Image();
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
    await img.decode();
    const canvas = node("canvas");
    canvas.width = width * 2;
    canvas.height = height * 2;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw Error("This browser cannot prepare an image.");
    ctx.scale(2, 2);
    ctx.drawImage(img, 0, 0);
    const blob = await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob(
        (b) => (b ? resolve(b) : reject(Error("Image unavailable."))),
        "image/png",
      ),
    );
    return new File([blob], "NBA-Tools-" + number + "-of-" + total + ".png", {
      type: "image/png",
    });
  } finally {
    wrapper.remove();
  }
}
