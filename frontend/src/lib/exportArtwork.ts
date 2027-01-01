import {
  artMatch,
  exportArt,
  rejectArt,
  readyArt,
  resolveArt,
  type Subject,
} from "./artwork";

export type CellArt = Subject & { kind: "thumbnail" | "mark"; column: string };

// Finish one bounded panel (including lazy images and an error fallback after
// React replaces a failed jersey). A slow provider must not hang Share.
export async function prepareArtwork(
  card: HTMLElement | null,
  rows: CellArt[] = [],
) {
  const index = await readyArt();
  const cells = new Map<CellArt, string>();
  if (!index?.size) return cells;
  const pending = new Map<string, HTMLImageElement>();
  const frame = () =>
    new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
  let stopped = false;
  async function decode(img: HTMLImageElement) {
    if (!img.complete) img.loading = "eager";
    if (!img.complete || img.naturalWidth)
      await img.decode().catch(() => undefined);
  }
  async function prepare() {
    await frame();
    const visible = [
      ...document.querySelectorAll<HTMLImageElement>("img[data-local-art]"),
    ];
    for (const img of visible)
      if (
        img.dataset.artMatch === "exact" ||
        img.dataset.artMatch === "timeless"
      )
        pending.set(img.src, img);
    const pictures = async () => {
      if (!card) return;
      const tried = new Set<string>();
      for (let i = 0; i < 5 && !stopped; i++) {
        const imgs = [
          ...card.querySelectorAll<HTMLImageElement>("img[data-local-art]"),
        ].filter((img) => !tried.has(img.src));
        if (!imgs.length) break;
        await Promise.all(
          imgs.map((img) => {
            tried.add(img.src);
            return decode(img);
          }),
        );
        await frame();
      }
    };
    await Promise.all([
      pictures(),
      ...rows.map(async (row) => {
        for (const path of resolveArt(index, row.kind, row)) {
          const image = index!.get(path)!;
          const match = artMatch(image, row.season, row.since);
          if (stopped || !image.share || match === "representative") return;
          let img = pending.get(image.url);
          if (!img) {
            img = new Image();
            img.crossOrigin = "anonymous";
            img.dataset.localArt = path;
            img.dataset.artMatch = match;
            img.src = image.url;
            pending.set(image.url, img);
          }
          await decode(img);
          if (stopped) return;
          if (img.complete && !img.naturalWidth) rejectArt(image.url);
          if (img.complete && img.naturalWidth) {
            const data = exportArt(img);
            if (data) cells.set(row, data);
            return;
          }
        }
      }),
    ]);
  }
  let timer: number | undefined;
  try {
    await Promise.race([
      prepare(),
      new Promise((_, reject) => {
        timer = window.setTimeout(
          () => reject(Error("Artwork is still loading.")),
          3500,
        );
      }),
    ]);
  } finally {
    stopped = true;
    clearTimeout(timer);
  }
  return cells;
}
