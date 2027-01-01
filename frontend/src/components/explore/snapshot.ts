import { shortDate } from "../../lib/displayDates";
import { panelSize, type Grid, type ImageScope } from "./image";
import { snapshotFonts } from "./snapshotFonts";
import { keepUnits } from "./cardText";
import { exportArt, exportUniform } from "./artwork";
import { normalizeTeamAbbreviation } from "../../lib/identity";
import { prepareArtwork } from "../../lib/exportArtwork";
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
      "text-wrap",
      "overflow",
      "overflow-wrap",
      "word-break",
      "padding",
      "margin",
      "border",
      "box-shadow",
      "border-top",
      "border-bottom",
      "border-left",
      "border-right",
      "border-radius",
      "gap",
      "flex-wrap",
      "align-items",
      "align-self",
      "justify-content",
      "justify-items",
      "border-spacing",
      "border-collapse",
      "table-layout",
      "min-height",
      "max-width",
      "vertical-align",
    ];
    if (el.matches("img, .barTrack i, .crest, .versus, .matchArt"))
      rules.push(
        "top",
        "right",
        "bottom",
        "left",
        "width",
        "height",
        "max-height",
        "opacity",
        "z-index",
      );
    if (el.matches("table,.exportRoot")) rules.push("width");
    if (el.matches("th,td,.barTrack,.barTrack>span")) rules.push("height");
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
          "outline",
          "outline-offset",
          "box-shadow",
          "opacity",
          "mask-image",
          "transform",
          "box-sizing",
        ]) {
          const value = style.getPropertyValue(key);
          if (!value.includes("url(")) decoration.style.setProperty(key, value);
        }
        if (pseudo === "::before") el.prepend(decoration);
        else el.append(decoration);
      }
    }
    const values = rules.map((k) => [k, css.getPropertyValue(k)]);
    for (const [k, v] of values)
      if (!v.includes("url(")) el.style.setProperty(k, v);
  }
}
// Export just the rendered answer. UI controls and saved work stay local.
export function copyCard(card: HTMLElement) {
  const copy = card.cloneNode(false) as HTMLElement;
  for (const child of [...card.children]) {
    if (
      child.matches(
        ".hero,p,footer,.compareRows,.differences,[data-card-content]",
      )
    ) {
      const clone = child.cloneNode(true) as HTMLElement;
      const sources = child.querySelectorAll("img");
      clone.querySelectorAll("img").forEach((img, i) => {
        const src = sources[i];
        let data = exportArt(src);
        // A display grant alone cannot authorize a downloaded portrait.
        if (
          !data &&
          src.dataset.localArt &&
          src.classList.contains("portrait")
        ) {
          data = exportUniform(src);
          img.className = "uniform";
        }
        if (!data) {
          // Only the primary mark gets a replacement. Never reintroduce
          // a background watermark or duplicate the small name badge.
          const code =
            src.dataset.localArt &&
            src.matches(".matchArt > .clubMark:not(.faceThumb)") &&
            normalizeTeamAbbreviation(src.dataset.team);
          if (code) img.replaceWith(node("span", code, "crest"));
          else img.remove();
          return;
        }
        img.removeAttribute("data-local-art");
        img.removeAttribute("loading");
        img.removeAttribute("crossorigin");
        img.removeAttribute("srcset");
        img.src = data;
      });
      copy.append(clone);
    }
  }
  // A static image cannot open the calculation. Keep the verified
  // explanation and its numbers whether the disclosure was open or not.
  for (const steps of copy.querySelectorAll("details.rounding")) {
    const plain = node(
      "p",
      steps.querySelector(":scope > summary")?.textContent ?? "",
      "note rounding",
    );
    for (const line of steps.querySelectorAll(":scope > span")) {
      plain.append(node("span", line.textContent ?? ""));
    }
    steps.replaceWith(plain);
  }
  copy
    .querySelectorAll(
      "button,form,input,img:not([src^='data:image/']),a,dialog,details,svg,textarea,select",
    )
    .forEach((n) => n.remove());
  copy.style.marginTop = "12px";
  return copy;
}
// Layout uses nonbreaking spaces inside dates and units. Compare visible
// wording independently from whitespace without rewriting the actual text.
export function remainingContext(content: string, context: string[]) {
  const normalize = (text: string) => text.toLowerCase().replace(/\s+/g, " ");
  const shown = normalize(content);
  return context
    .filter(
      (line) => !shown.includes(normalize(line).replace(/^stat lines · /, "")),
    )
    .join(" · ");
}
export async function snapshot(
  card: HTMLElement,
  grid: Grid,
  scope: ImageScope,
  context: string[],
  number: number,
  total: number,
) {
  await document.fonts?.ready;
  const pictures = await prepareArtwork(
    scope === "Table" ? null : card,
    scope === "Card" ? [] : grid.art,
  );
  const wrapper = node("div");
  wrapper.style.cssText =
    "position:fixed;left:-12000px;top:0;pointer-events:none;";
  const root = node("div", undefined, "explore exportRoot");
  const size = panelSize(grid);
  root.style.width = size.width + "px";
  root.style.padding = "18px";
  root.style.backgroundColor = getComputedStyle(document.body).backgroundColor;
  root.style.setProperty(
    "--ink",
    getComputedStyle(card).getPropertyValue("--ink"),
  );
  wrapper.append(root);
  const copy = scope !== "Table" ? copyCard(card) : null;
  const footer = copy?.querySelector("footer");
  const mark = node("b", "NBA Tools");
  if (copy && footer && total === 1) {
    copy.style.marginTop = "0";
    footer.style.minHeight = "44px";
    footer.style.paddingRight = "16px";
    mark.style.fontSize = "13px";
    mark.style.marginLeft = "auto";
    footer.append(mark);
  } else {
    const brand = node("div", undefined, "spread");
    brand.append(mark);
    if (total > 1) brand.append(node("small", number + " / " + total));
    root.append(brand);
  }
  if (copy) root.append(copy);
  // Every table panel must stand alone. When a card is present, its visible
  // scope, cutoff and caveats need to appear only once in the image.
  const info = node(
    "p",
    keepUnits(remainingContext(root.textContent ?? "", context)),
  );
  info.style.margin = "12px 0";
  if (info.textContent) root.append(info);
  if (scope !== "Card") {
    const table = node("table");
    if (copy && !info.textContent) table.style.marginTop = "16px";
    table.style.tableLayout = "fixed";
    const header = table.createTHead().insertRow();
    grid.columns.forEach((c, i) => {
      const cell = node("th", c.name, c.featured ? "featured" : "");
      if (size.cells[i]) cell.style.width = size.cells[i] + "px";
      header.append(cell);
    });
    const summary = grid.columns.map((c) => c.summary);
    if (summary.some(Boolean)) {
      const footer = table.createTFoot().insertRow();
      for (const [i, value] of summary.entries())
        footer.append(
          node(
            i === 0 ? "th" : "td",
            value ?? "",
            grid.columns[i].featured ? "featured" : "",
          ),
        );
    }
    const body = table.createTBody();
    for (const [position, row] of grid.rows.entries()) {
      const line = body.insertRow();
      const art = grid.art?.[position];
      row.forEach((value, i) => {
        const cell = node(
          "td",
          grid.columns[i]?.date
            ? value.split("\n").map(shortDate).join("\n")
            : value,
          grid.columns[i]?.featured ? "featured" : "",
        );
        if (
          (grid.columns[i]?.rankBy ||
            (grid.columns[i]?.featured && summary.some(Boolean))) &&
          value.includes("\n")
        ) {
          const [reading, ...detail] = value.split("\n");
          cell.textContent = reading;
          const context = node("small", detail.join(" "));
          context.style.cssText =
            "display:block;font-weight:500;font-size:11px";
          cell.append(context);
        }
        if (art && grid.columns[i]?.name === art.column) {
          const data = pictures.get(art);
          if (data) {
            const img = node("img");
            img.src = data;
            img.style.cssText =
              "width:20px;height:20px;object-fit:contain;margin-right:4px;vertical-align:middle";
            cell.prepend(img);
          }
        }
        line.append(cell);
      });
    }
    for (const cell of table.querySelectorAll<HTMLElement>("td,th")) {
      if (grid.columns[(cell as HTMLTableCellElement).cellIndex].identity)
        cell.style.textAlign = "left";
      // Date pairs and supporting inputs have intentional line breaks.
      // Keep each with its own label instead of joining it to the next date.
      cell.style.whiteSpace = "pre-line";
      cell.style.overflowWrap = "anywhere";
      cell.style.fontSize = "14px";
      cell.style.lineHeight = "1.3";
      cell.style.padding = "5px";
    }
    root.append(table);
  }
  document.body.append(wrapper);
  try {
    // The copies are data URLs. Let the browser resolve their intrinsic
    // dimensions before freezing the layout into the downloadable image.
    await Promise.allSettled(
      [...root.querySelectorAll("img")].map((img) => img.decode()),
    );
    paint(root);
    const width = root.offsetWidth,
      height = root.offsetHeight;
    if (height > 2600 || !height || root.scrollWidth > width + 1)
      throw Error(
        "This image does not fit. Select fewer columns or use a data file.",
      );
    const fonts = await snapshotFonts();
    if (fonts) root.prepend(node("style", fonts));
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
