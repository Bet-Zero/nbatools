import faces from "../../assets/fonts/fonts.css?inline";

// An SVG image cannot reference a page's stylesheets or load a separate
// font. Embed only the local faces already in use, reusing them across panels.
const cached = new Map<string, Promise<string>>();
async function inline(rule: CSSFontFaceRule) {
  const src = rule.style.getPropertyValue("src");
  const path = src.match(/url\(["']?([^"')]+)["']?\)/)?.[1];
  if (!path) return "";
  const url = new URL(path, location.href);
  if (url.origin !== location.origin || !url.pathname.endsWith(".woff2"))
    return "";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 1800);
  try {
    const response = await fetch(url, {
      signal: controller.signal,
      cache: "force-cache",
      redirect: "error",
    });
    if (!response.ok) return "";
    const data = new Uint8Array(await response.arrayBuffer());
    if (
      data.length > 150000 ||
      String.fromCharCode(...data.slice(0, 4)) !== "wOF2"
    )
      return "";
    let binary = "";
    for (const byte of data) binary += String.fromCharCode(byte);
    return rule.cssText.replace(path, "data:font/woff2;base64," + btoa(binary));
  } finally {
    clearTimeout(timer);
  }
}

export async function snapshotFonts() {
  try {
    if (!document.fonts || !window.CSSStyleSheet?.prototype.replaceSync)
      return "";
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(faces);
    const loaded = [...document.fonts].filter(
      (font) => font.status === "loaded",
    );
    const fonts: Promise<string>[] = [];
    for (const rule of sheet.cssRules) {
      if (!(rule instanceof CSSFontFaceRule)) continue;
      const family = rule.style.fontFamily.replaceAll('"', "");
      const range = rule.style.getPropertyValue("unicode-range");
      if (
        !loaded.some(
          (f) =>
            f.family.replaceAll('"', "") === family && f.unicodeRange === range,
        )
      )
        continue;
      let data = cached.get(rule.cssText);
      if (!data) {
        data = inline(rule).catch(() => "");
        cached.set(rule.cssText, data);
      }
      fonts.push(data);
    }
    return (await Promise.all(fonts)).join("\n");
  } catch {
    // Older browsers still get a complete image in the system fallback.
    return "";
  }
}
