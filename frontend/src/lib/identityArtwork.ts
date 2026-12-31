import { hosted, resolveArt, useArtwork, type Subject } from "./artwork";

// Older result views accept a URL rather than an Art element. Once the
// collection is enabled, a miss must stay a miss, including during load.
export function useIdentityArtwork() {
  const index = useArtwork();
  return (subject: Subject, legacy?: string | null) => {
    if (!hosted) return legacy;
    const key = resolveArt(
      index,
      subject.person ? "thumbnail" : "mark",
      subject,
    )[0];
    return key ? index?.get(key)?.url : null;
  };
}
