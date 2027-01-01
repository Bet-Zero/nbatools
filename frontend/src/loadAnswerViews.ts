export type AnswerViews = typeof import("./answerViews");
let ready: AnswerViews | undefined;
let failed = false;
let retries = 0;

// Only retry the dynamic answer entry linked by the running app. Never
// import a previous release's file when a tab outlives a deployment.
export function answerAsset(build: import("vite").Manifest, path: string) {
  const entry = build["index.html"],
    key = "src/answerViews.ts",
    view = build[key];
  if (
    entry?.isEntry &&
    path === "/" + entry.file &&
    entry.dynamicImports?.includes(key) &&
    view?.isDynamicEntry &&
    typeof view.file === "string" &&
    /^assets\/answerViews-[\w-]+\.js$/.test(view.file)
  )
    return "/" + view.file;
}

// A browser can cache a failed module fetch for this page's lifetime.
// On retry, use the same release's hashed URL with a fresh query.
async function retry(signal: AbortSignal): Promise<AnswerViews> {
  const res = await fetch("/assets/manifest.json", {
    signal,
    cache: "no-store",
  });
  if (!res.ok) throw Error("Could not read build manifest");
  const manifest: import("vite").Manifest = await res.json();
  const file = answerAsset(manifest, new URL(import.meta.url).pathname);
  if (!file) throw Error("Different build");
  signal.throwIfAborted();
  return import(/* @vite-ignore */ file + "?retry=" + ++retries);
}

export async function loadAnswerViews(signal: AbortSignal, retrying: boolean) {
  signal.throwIfAborted();
  if (ready) return ready;
  // A replacement can share the original native import. Only an actual
  // failure or an explicit retry of a stalled display needs a fresh URL.
  const request = (
    import.meta.env.PROD && (retrying || failed)
      ? retry(signal)
      : import("./answerViews")
  ).then((views) => {
    if (
      !views.Board ||
      !views.GameAnswer ||
      !views.Inline ||
      !views.Research ||
      !views.planSplit
    )
      throw Error("Incomplete answer display");
    return (ready ??= views);
  });
  request.catch(() => {
    failed = true;
  });
  return Promise.race([
    request,
    new Promise<never>((_, reject) =>
      signal.addEventListener("abort", reject, { once: true }),
    ),
  ]);
}
