import { sampleRow } from "./answerComparison";
import type { Game } from "../../api/search";
import type { GameOrigin } from "./GameScore";
import type { ReactNode } from "react";
import type { LogView, SampleRow } from "./logs";
import LogProgress from "./LogProgress";
import { logMetric } from "./logs";
import { useId, useLayoutEffect, useRef } from "react";
import type { SearchPage } from "../../api/search";
import type { Answer, Sample } from "./answer";
import {
  matchingTrials,
  appearanceView,
  studyTarget,
  linkedTarget,
  type StudyAppearance,
  type StudyTarget,
} from "./studyGames";
import type { GameLogs, useLogPages } from "./useGameLogs";
import ExpandableLog from "./ExpandableLog";
import StudyLog from "./StudyLog";
import usePresentation from "../../hooks/usePresentation";
import { splitLabel } from "./answerSplit";
import { scopeParts } from "./answerScope";
import Icon from "./Icon";

export type PlotSource = {
  key: string;
  drill: number;
  label: string;
  fields: string[];
  games?: Game[];
  // Only used to discover available secondary stats. Never chart a partial log.
  preview?: Game[];
  origin: GameOrigin;
  collect: () => () => void;
  progress: (stop: () => void, resume: () => void) => ReactNode;
  view?: LogView;
  file:
    | { type: "game"; item: SampleRow; columns?: string[] }
    | { type: "study"; item: StudyTarget; records?: StudyAppearance[] };
};

type Studies = ReturnType<typeof useLogPages<StudyTarget, StudyAppearance>>;
export function seriesSource(
  target: StudyTarget | SampleRow,
  games: GameLogs,
  studies: Studies,
  refresh: () => void,
  caption: string,
): PlotSource {
  const { label } = target;
  const key = target.key ?? label;
  if ("stage" in target) {
    const records = appearanceView(studies.logs[key]?.games, target.fields);
    return {
      key,
      label,
      drill: target.drill ?? 0,
      fields: target.fields,
      preview: studies.logs[key]?.partial?.map((r) => r.game),
      games: records?.map((r) => r.game),
      origin: {
        generation: target.result.generation,
        request: target.stage,
        caption,
        evidenceFields: target.evidenceFields,
        matching: matchingTrials(records, target.frequency?.matched),
        records: records ?? [],
      },
      collect: () => studies.collect(target),
      view: studies.logs[key]?.view,
      file: { type: "study", item: target, records: studies.logs[key]?.games },
      progress: (stop, resume) => (
        <LogProgress
          item={target}
          source={studies}
          refresh={refresh}
          stop={stop}
          resume={resume}
        />
      ),
    };
  }
  return gameSeries(target, games, refresh);
}

export function gameSeries(
  target: SampleRow,
  games: GameLogs,
  refresh: () => void,
): PlotSource {
  const { label } = target;
  const key = target.key ?? label;
  return {
    key,
    label,
    drill: target.drill ?? 0,
    fields: [logMetric(target.result), ...(games.columns ?? [])],
    games: games.logs[key]?.games,
    preview: games.logs[key]?.partial,
    origin: target.result,
    collect: () => games.collect(target),
    view: games.logs[key]?.view,
    file: { type: "game", item: target, columns: games.columns },
    progress: (stop, resume) => (
      <LogProgress
        item={target}
        source={games}
        refresh={refresh}
        stop={stop}
        resume={resume}
      />
    ),
  };
}
// Keep one-game logs available for download without pretending they
// describe a trend. Match by original drill, not table position.
export function sampleTrends(a: Answer, series: PlotSource[]) {
  const samples = a.rankedSamples ?? a.listing?.drills;
  if (!samples || a.ranking?.game) return [];
  const longer = new Set(
    samples.filter((x) => x.games! > 1).map((x) => x.drill),
  );
  return series.filter((p) => longer.has(p.drill));
}

export type RowControl = {
  label: string;
  content?: ReactNode;
  id?: string;
  open: boolean;
  anchor?: (button: HTMLButtonElement | null) => void;
  toggle: (trigger: HTMLButtonElement) => void;
};
export type RowControls = Record<number, RowControl | undefined>;

// Anchor every control to the original result index, never to the
// temporary position produced by a display sort. The full evidence
// view remains reachable with its own untouched source definition.
export default function useSampleEvidence(
  a: Answer,
  owner: object,
  games: GameLogs,
  studies: ReturnType<typeof useLogPages<StudyTarget, StudyAppearance>>,
  refresh: () => void,
  inspect: (page: SearchPage) => void,
) {
  const first = a.lists?.[0];
  const preview = first && games.logs[first.key ?? first.label];
  const [selected, select] = usePresentation<number>(
    owner,
    "sample",
    first && (preview?.games || preview?.partial) ? first.drill : -1,
  );
  const trigger = useRef<HTMLButtonElement | null>(null);
  const id = useId();
  const pendingAnchor = useRef<{
    button: HTMLButtonElement;
    top: number;
  } | null>(null);
  // Switching rows can remove a long disclosure above the next trigger.
  // Keep that button in place, including when a sorted table is re-used.
  useLayoutEffect(() => {
    const anchor = pendingAnchor.current;
    pendingAnchor.current = null;
    if (!anchor?.button.isConnected) return;
    const shift = anchor.button.getBoundingClientRect().top - anchor.top;
    if (Math.abs(shift) > 1) window.scrollBy(0, shift);
  }, [selected]);
  const controls: RowControls = {};
  const plots: PlotSource[] = [];
  const { source: r } = a;
  const split = a.layout === "dimension" || a.presenceLogs;
  const samples = a.rankedSamples ?? a.listing?.drills;
  if (
    !a.linked &&
    !a.comparison &&
    !(a.subset && a.comparisonText) &&
    !a.presenceLogs &&
    !(a.field && a.whole) &&
    !a.streak?.names &&
    !samples
  )
    return;
  const entry = a.ranking?.entry;
  const label = (x: Sample) =>
    entry?.get(x).label ??
    a.streak?.names?.get(x.drill) ??
    a.listing?.splits?.names.get(x.drill) ??
    a.field?.names.get(x.drill) ??
    (split ? splitLabel(a, x) : x.name);
  const hide = () => {
    select(-1);
    if (trigger.current?.isConnected)
      trigger.current.focus({ preventScroll: true });
  };
  const scope = a.linked ? [] : [...scopeParts(a), a.absence?.notice];
  const targets =
    a.linked && "view" in r
      ? a.linked.sides.map((link) => ({
          drill: link.index,
          name: link.label,
          heading: [a.linked!.who, link.label].join(" · "),
          item: linkedTarget(r, link),
          row: undefined,
          caption: [a.linked!.who, a.linked!.heading, link.label].join(" · "),
        }))
      : (samples ?? a.field?.points.map((p) => p.x) ?? a.ordered).flatMap(
          (x) => {
            const name = label(x);
            const item = "view" in r ? studyTarget(a, x, name) : undefined;
            const row = sampleRow(a, x, name);
            if (!item && !row) return [];
            const caption = [
              entry?.get(x).label ??
                a.meetings?.labels?.get(x.drill) ??
                a.listing?.splits?.names.get(x.drill) ??
                x.name,
              (split || a.field || a.streak) && name,
              ...scope,
            ]
              .filter(Boolean)
              .join(" · ");
            const heading =
              (split || a.field) && x.name && !name.includes(x.name)
                ? [x.name, name].join(" · ")
                : name;
            return [{ drill: x.drill, name, heading, item, row, caption }];
          },
        );
  for (const { drill, name, heading, item, row, caption } of targets) {
    const open = drill === selected;
    const control: RowControl = {
      open,
      label: name,
      id: open ? id : undefined,
      anchor: open
        ? (button) => {
            trigger.current = button;
          }
        : undefined,
      toggle: (button) => {
        if (open) return hide();
        if (selected >= 0)
          pendingAnchor.current = {
            button,
            top: button.getBoundingClientRect().top,
          };
        trigger.current = button;
        select(drill);
        if (item) studies.expand(item);
        if (row) {
          const log = games.logs[row.key ?? row.label];
          if (!log?.games && !log?.partial) games.expand(row);
        }
      },
    };
    controls[drill] = control;
    const target = item ?? row;
    if (target)
      plots.push(seriesSource(target, games, studies, refresh, caption));
    if (open)
      control.content = (
        <div
          id={id}
          role="region"
          aria-label={heading + " games"}
          className="explore sampleEvidence"
          key={drill}
        >
          <div className="spread">
            <h3>{heading}</h3>
            <button
              onClick={() =>
                inspect({
                  request: r.request,
                  generation: r.generation,
                  drill: item?.drill ?? drill,
                  ...("view" in r
                    ? {
                        view: item?.link?.stage.name ?? r.view,
                        page_size: r.page_size,
                      }
                    : {}),
                })
              }
            >
              Full evidence <Icon name="forward" size={14} />
            </button>
          </div>
          {item ? (
            <StudyLog
              sourceLabel={heading}
              item={item}
              source={studies}
              caption={caption}
              open={false}
              show={hide}
              hide={hide}
              refresh={refresh}
            />
          ) : (
            row && (
              <ExpandableLog
                sourceLabel={heading}
                item={row}
                source={games}
                trigger={() => trigger.current}
                refresh={refresh}
                hide={hide}
              />
            )
          )}
        </div>
      );
  }
  if (!plots.length) return;
  return { controls, plots };
}
