import { stretchColumns } from "./studyContext";
import { summaryMark } from "./summaryMark";
import type { Column } from "./boardColumns";
import type { ResultRow } from "../../api/search";
import { readingAttempts, shot } from "./linePhrase";
import {
  columnHeading,
  noRateCell,
  cellText,
  displaySample,
} from "./answerMeasures";
import type { Answer, Sample } from "./answer";
import type { SearchResult, StudyResult } from "../../api/study";
import type { Grid } from "./image";
import { splitLabel } from "./answerSplit";
import { shortDate } from "../../lib/displayDates";
import { studyHeader, studyColumns, studyValue } from "./studyCard";
import { sampleField, columnLabel, rateLabels } from "../../lib/studyDisplay";

// A sort still uses the opaque wire key. Name it the same way in
// the accessible control, visible order notice and standalone file.
export function sortTitle(r: StudyResult, key: string, a?: Answer) {
  return (
    a?.pool?.header.get(key) ??
    a?.reduction?.headers.get(key) ??
    a?.frequency?.headers.get(key) ??
    a?.ranking?.entry?.titles.get(key) ??
    a?.series?.columns.find((c) => c.key === key)?.label ??
    a?.measures.find((c) => c.key === key)?.label ??
    columnLabel(r, key)
  );
}

// A verified zero-attempt sample can appear in the population without
// a place. Keep the missing standing visible in both types of table.
export function rankMark(
  { rank, tied }: Pick<Sample["row"], "rank" | "tied">,
  compact = false,
) {
  if (rank == null) return "—";
  if (!tied || tied < 2) return String(rank);
  return compact ? "T" + rank : rank + "=";
}

// Match a requested rate to its own sample. A valid percentage can
// survive unavailable inputs. A preset column, weighted denominator,
// provisional interval or formula with the same name isn't a shot pair.
export function shotDetail(
  a: Answer | undefined,
  row: Sample["row"],
  key: string,
) {
  const sample = displaySample(a, row);
  const m = a?.measures.find((c) => c.key === key);
  const v = sample?.values[key];
  if (
    !m ||
    m.derived ||
    m.basis !== "fraction" ||
    !shot[m.metric] ||
    !sample?.certain ||
    !v ||
    v.uncertain ||
    v.noAttempts
  )
    return;
  return readingAttempts(v, m) ?? "Attempts unavailable";
}

// A table preset adds supporting columns only. A rank calls attention
// to its ordering measure, an ordinary stat line to all requested stats.
export function tableReadings(a: Answer, cols: Column[]) {
  const ranked = !!a.rank;
  const columns = cols.map((c, i) => ({
    name: c.title,
    metric: c.metric,
    featured: ranked ? !i : a.requested.some((m) => m.key === c.key),
    rankBy: ranked && !i,
  }));
  function cell(row: ResultRow, c: Column) {
    const text = cellText(a, row, c.key) ?? c.show(row);
    const detail =
      a.shooting && c === cols[0]
        ? a.shooting.detail(row)
        : shotDetail(a, row, c.key);
    return { text, detail };
  }
  return {
    cell,
    columns,
    values: (row: ResultRow) =>
      cols.map((c) => {
        const { text, detail } = cell(row, c);
        return detail ? text + "\n" + detail : text;
      }),
  };
}

// A display sort or subset can retain the original sample references.
// A refresh, stage switch or drill cannot borrow the earlier answer.
export function sameAnswer(data: SearchResult, a: Answer) {
  const r = a.source;
  return (
    data.request === r.request &&
    data.generation === a.generation &&
    data.cutoff === r.cutoff &&
    data.drill === r.drill &&
    ("view" in data ? "view" in r && data.view === r.view : !("view" in r))
  );
}

// A subset may omit the other value that would round to the same label.
// Retain the original primary reading, including for a context row whose
// display group was relabelled. GP and a sort key need not be the same
// column as the primary credit in the file.
export function fileReadings(data: SearchResult, a?: Answer) {
  if (!a || "view" in data || !sameAnswer(data, a) || data.drill != null)
    return;
  const { calculation, analysis } = data.request;
  const log =
    calculation === "games" &&
    (a.lists || a.purpose === "list") &&
    a.measures[0]?.metric === data.request.metric
      ? a.measures[0]
      : undefined;
  if (calculation !== "average" && calculation !== "rate" && !log) return;
  const key = log?.key ?? analysis?.measures[0] ?? "primary";
  const values = new Map<
    ResultRow["sample"],
    { raw: number; text: string; logUnit?: string }
  >();
  for (const s of a.companion ? [...a.rows, a.companion] : a.rows) {
    if (!("sample" in s.row) || !s.certain) continue;
    const v = s.values[key];
    if (v && !v.uncertain && v.raw != null)
      values.set(s.row.sample, {
        raw: v.raw,
        text: v.text,
        logUnit: log?.label,
      });
  }
  return values;
}

export function comparisonTable(data: SearchResult, a: Answer) {
  const partial = a.provisional;
  const evidence = partial ?? a.observed;
  // Independent bounds would lose the pairing of dates and credits.
  if (partial?.histories) return;
  const split =
    a.layout === "dimension" || !!a.splitTeammate || !!partial?.split;
  const { field } = a;
  if (!a.comparisonText && !a.listing && !field && !partial) return;
  if (
    !sameAnswer(data, a) ||
    data.drill != null ||
    ("view" in data && data.support)
  )
    return;
  const samples = data.rows.map((x) => a.locate(x));
  if (!samples.every((x): x is Sample => x != null)) return;
  const { requested } = a;
  const measures = a.observed?.listing.featured ?? a.measures;
  const record =
    measures.length === 1 &&
    measures[0].basis === "record" &&
    samples.every((x) => x.record);
  const subject =
    a.listing?.splits?.caption ??
    a.pool?.caption ??
    (field
      ? field.caption
      : split
        ? (a.splitLabels?.caption ?? "Sample")
        : a.subject === "team"
          ? "Team"
          : "Player");
  const includeGames =
    (!a.summary || !!a.outputs?.series) &&
    !a.court?.frame?.lineup &&
    a.reduction?.measures[0]?.metric !== "frequency" &&
    !a.onePerformance &&
    !measures.some((c) => c.metric === "games");
  const stretch = stretchColumns(a);
  const other = a.reduction
    ? []
    : a.pool
      ? [...a.pool.header.keys()].slice(2)
      : "view" in data
        ? studyColumns(data, undefined, a.outputs).filter(
            (k) =>
              stretch?.available(k) !== false &&
              k !== a.outputs?.series?.games &&
              (k.includes(".") || k === "slots" || !sampleField(data, k)) &&
              !requested.some((c) => c.key === k),
          )
        : [];
  const dates =
    !a.dated &&
    stretch?.dates !== false &&
    samples.some(
      (x) => x.dates || (evidence && a.outputs?.endpoints && "keys" in x.row),
    );
  const ranked =
    a.summary?.ranked ||
    (field && a.rank) ||
    a.observed?.ranked ||
    a.court?.ranked;
  const minutes =
    a.court?.data && samples.some((x) => a.court?.data?.get(x.drill)?.duration);
  const grid: Grid = {
    columns: [
      ...(ranked ? [{ name: "Rank", fixed: true }] : []),
      {
        name: subject,
        identity: true,
        fixed: true,
        fitLabel: split || !!field || !!a.listing?.splits,
      },
      ...(minutes ? [{ name: "Time", fixed: true }] : []),
      ...(includeGames
        ? [
            {
              name: a.countLabel ?? "GP",
              fixed: true,
            },
          ]
        : []),
      ...measures.map((m) => ({
        name: columnHeading(m),
        metric: m.metric,
        featured: true,
      })),
      ...(record ? [{ name: "Win %" }] : []),
      ...other.map((k) => ({
        name:
          a.pool?.header.get(k) ??
          ("view" in data ? studyHeader(data, k, true, a.outputs).label : k),
      })),
      ...(dates
        ? [
            {
              name:
                partial && !("view" in data)
                  ? "Verified dates"
                  : stretch
                    ? "Counted dates"
                    : "First / last",
              date: true,
            },
          ]
        : []),
    ],
    art:
      field || a.pool
        ? undefined
        : samples.map((x) => ({ ...x.art, kind: "mark", column: subject })),
    rows: samples.map((x) => {
      const row = x.row;
      const provisional = evidence?.get(x);
      return [
        ...(ranked ? [rankMark(row)] : []),
        (a.listing?.splits?.names.get(x.drill) ??
          field?.names.get(x.drill) ??
          (split ? splitLabel(a, x) : x.name)) +
          (a.observed?.grid && "keys" in row && row.context.subtotal
            ? " · Subtotal"
            : ""),
        ...(minutes ? [a.court?.data?.get(x.drill)?.duration ?? "—"] : []),
        ...(includeGames ? [provisional?.gp ?? String(x.games)] : []),
        ...measures.map((m) => {
          const reading = provisional?.readings[m.key];
          if (reading)
            return (
              (reading.possible
                ? "Possible "
                : reading.unbounded && "sample" in row
                  ? "Verified "
                  : "") +
              reading.value +
              (reading.inputs ? "\n" + reading.inputs : "")
            );
          const v = x.values[m.key];
          const possible = a.summary?.possible(x, m.key);
          if (possible) return possible;
          const mark =
            "view" in data && "keys" in row && summaryMark(data, row, m.key);
          if (mark) return v.text + "\n" + mark.text;
          if (v.trials)
            return (
              v.text +
              (m.basis === "count" && !v.uncertain ? " " : "\n") +
              v.trials +
              " games"
            );
          if (v.noAttempts && x.certain) return noRateCell(v)!;
          const attempts = shotDetail(a, row, m.key);
          if (attempts) return v.text + "\n" + attempts;
          const inputs =
            "keys" in row
              ? rateLabels(row, m.key)
              : v.inputs?.every((n) => n != null)
                ? v.inputs
                : undefined;
          return (
            v.text +
            (inputs?.length ? "\n" + inputs.map((n) => n ?? "—").join("/") : "")
          );
        }),
        ...(record ? [x.record!.percent] : []),
        ...other.map((k) =>
          "view" in data && "keys" in row
            ? studyValue(data, row, k, a.outputs)
            : "—",
        ),
        ...(dates
          ? [
              (x.dates
                ? [...new Set(x.dates)].map(shortDate).join("\n")
                : undefined) ??
                ("view" in data && "keys" in row && evidence
                  ? ["first_date", "last_date"]
                      .map((k) =>
                        data.columns[k] ? studyValue(data, row, k) : "—",
                      )
                      .join("\n")
                  : "—"),
            ]
          : []),
      ];
    }),
  };
  return {
    grid,
    captionNotes: evidence?.captionNotes ?? a.pregame?.captionNotes,
    label: a.listing
      ? (a.pool ? a.pool.reference.team + " · " : "") + a.listing.heading
      : field
        ? field.heading
        : split
          ? "Split"
          : partial && samples.length === 1
            ? "Sample"
            : "Comparison",
    wording:
      a.listing?.standalone ??
      partial?.standalone ??
      field?.standalone ??
      a.comparisonText!.standalone,
  };
}
