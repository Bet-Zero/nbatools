// This index is its own lazy chunk. Even tiny team marks stay separately
// cacheable. Never import this module statically into the entry point.
export const files = import.meta.glob<string>(
  "../../assets/{players,players/thumbs,teams}/*.{webp,png}",
  { eager: true, query: "?url&no-inline", import: "default" },
);
