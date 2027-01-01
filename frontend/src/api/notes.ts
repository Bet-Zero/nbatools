/** Optional, parallel to notes on the same page. Unknown codes and old
 * responses retain their original text. A code provides context for an
 * explanation, never permission to infer an answer or fill in a sample. */
export type NoteInfo = {
  code: string;
  key?: string;
  count?: number;
  player_id?: number;
  by_subject?: [id: number, count: number][];
};
export type NoteSource = {
  notes: string[];
  note_info?: (NoteInfo | null)[];
};

export function annotation(r: NoteSource, text: string) {
  if (!r.note_info || r.note_info.length !== r.notes.length) return;
  const i = r.notes.indexOf(text);
  if (i < 0 || r.notes.lastIndexOf(text) !== i) return;
  return r.note_info[i] ?? undefined;
}

export function tagged(r: NoteSource, text: string, ...codes: string[]) {
  const info = annotation(r, text);
  return !!info && codes.includes(info.code);
}

export function notice(
  r: NoteSource,
  code: string,
  match?: (info: NoteInfo) => boolean,
) {
  return r.notes?.find((text) => {
    const info = annotation(r, text);
    return info?.code === code && (!match || match(info));
  });
}

export function additionsNote(
  r: NoteSource,
  text: string,
  count?: number | null,
) {
  const info = annotation(r, text);
  return (
    info?.code === "possible_additions" &&
    !!count &&
    (info.count == null || info.count === count)
  );
}

export function excludedNote(r: NoteSource, text: string, count: number) {
  const info = annotation(r, text);
  return (
    info?.count === count &&
    (info.code === "excluded_conditions" || info.code === "excluded_support")
  );
}

/** Notes on a follow-up preview precede the selected result's notes.
 * Keep indices aligned through deduplication. Ambiguous text stays visible. */
export function combineNotes(...sources: NoteSource[]): NoteSource {
  const merged = new Map<string, NoteInfo | null>();
  for (const source of sources) {
    for (const line of source.notes) {
      const next = annotation(source, line) ?? null;
      const previous = merged.get(line);
      merged.set(
        line,
        previous === undefined ||
          (previous?.code === next?.code &&
            previous?.count === next?.count &&
            previous?.key === next?.key &&
            previous?.player_id === next?.player_id &&
            JSON.stringify(previous?.by_subject) ===
              JSON.stringify(next?.by_subject))
          ? next
          : null,
      );
    }
  }
  return {
    notes: [...merged.keys()],
    // An older subset with no codes clears any annotations inherited
    // from the original result, even if the number of notes is the same.
    note_info: sources.some((s) => s.note_info)
      ? [...merged.values()]
      : undefined,
  };
}

// Coverage is a client notice. Never assign it a statistical method code.
export function fileNotes(source: NoteSource, warning?: string): NoteSource {
  const { notes, note_info } = source;
  return warning && !notes.includes(warning)
    ? {
        notes: [...notes, warning],
        note_info: note_info && [...note_info, null],
      }
    : { notes, note_info };
}

// Only an exhaustive, disjoint attribution can be named on the card.
// The answer must also bind the IDs to the actual displayed subjects.
export function attributed(
  pairs: unknown,
  count?: number,
): pairs is [number, number][] {
  return (
    Array.isArray(pairs) &&
    pairs.length >= 2 &&
    pairs.length <= 4 &&
    pairs.every(
      (p) =>
        Array.isArray(p) &&
        p.length === 2 &&
        Number.isSafeInteger(p[0]) &&
        p[0] > 0 &&
        Number.isSafeInteger(p[1]) &&
        p[1] >= 0,
    ) &&
    new Set(pairs.map((p) => p[0])).size === pairs.length &&
    pairs.reduce((n, p) => n + p[1], 0) === count
  );
}

export function validNotes(notes: unknown, info: unknown): notes is string[] {
  return (
    Array.isArray(notes) &&
    notes.every((n) => typeof n === "string") &&
    (info === undefined ||
      (Array.isArray(info) &&
        info.length === notes.length &&
        info.every(
          (n) =>
            n === null ||
            (typeof n === "object" &&
              typeof n.code === "string" &&
              (n.count === undefined ||
                (Number.isSafeInteger(n.count) && n.count >= 0)) &&
              (n.player_id === undefined ||
                (Number.isSafeInteger(n.player_id) && n.player_id > 0)) &&
              (n.by_subject === undefined ||
                attributed(n.by_subject, n.count)) &&
              (n.key === undefined || typeof n.key === "string")),
        )))
  );
}
