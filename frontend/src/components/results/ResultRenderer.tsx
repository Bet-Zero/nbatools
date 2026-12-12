import type { CSSProperties, ReactNode } from "react";
import type { QueryResponse } from "../../api/types";
import {
  normalizeDisplayMode,
  type DisplayMode,
  type DisplayModeInput,
} from "../../displayMode";
import NoResultDisplay from "../NoResultDisplay";
import { resolveScopedTeamTheme } from "../../lib/identity";
import styles from "../../App.module.css";
import ComparisonResult from "./patterns/ComparisonResult";
import EntitySummaryResult from "./patterns/EntitySummaryResult";
import FallbackTableResult from "./patterns/FallbackTableResult";
import GameLogResult from "./patterns/GameLogResult";
import LeaderboardResult, {
  type LeaderboardLayout,
} from "./patterns/LeaderboardResult";
import MembershipResult from "./patterns/MembershipResult";
import PlayoffHistoryResult from "./patterns/PlayoffHistoryResult";
import RecordResult from "./patterns/RecordResult";
import RollingStretchResult from "./patterns/RollingStretchResult";
import SplitResult from "./patterns/SplitResult";
import StreakResult from "./patterns/StreakResult";
import TopPerformancesResult from "./patterns/TopPerformancesResult";
import ResultShell from "./primitives/ResultShell";

export type PatternConfig =
  | { type: "entity_summary"; sectionKey?: string }
  | { type: "membership" }
  | {
      type: "game_log";
      sectionKey?: string;
      summaryKey?: string;
      fallbackSectionKey?: string;
      mode?: "auto" | "player" | "team";
      metricKey?: string;
      preserveOrder?: boolean;
      showSummaryStrip?: boolean;
      rawDetailTitle?: string;
      detailSectionKeys?: string[];
      collapseToDetail?: boolean;
    }
  | {
      type: "leaderboard";
      layout?: LeaderboardLayout;
      sectionKey?: string;
      metricKey?: string;
      metricLabel?: string;
      sentenceMetricLabel?: string;
      valueSuffix?: string;
      verb?: string;
    }
  | {
      type: "top_performances";
      sectionKey?: string;
      subject: "player" | "team";
    }
  | { type: "rolling_stretch"; sectionKey?: string }
  | {
      type: "split";
      sectionKey?: string;
      summaryKey?: string | null;
      subject?: "player" | "team";
      bucketKey?: string;
      splitLabelOverride?: string;
      primaryDetailTitle?: string;
      summaryDetailTitle?: string | null;
    }
  | { type: "streak"; sectionKey?: string }
  | {
      type: "playoff_history";
      mode?: "history" | "round_record" | "matchup" | "appearances";
    }
  | { type: "comparison"; subject?: "player" | "team"; headToHead?: boolean }
  | {
      type: "record";
      mode:
        | "team_record"
        | "record_by_decade"
        | "record_by_decade_leaderboard"
        | "matchup_by_decade";
    }
  | { type: "fallback_table" };

interface Props {
  patterns?: readonly PatternConfig[];
  data: QueryResponse;
  displayMode?: DisplayModeInput;
  feedbackAction?: ReactNode;
  resultContext?: ReactNode;
}

/** The caller chooses presentation explicitly, independent of question text. */
export default function ResultRenderer({
  data,
  patterns = [],
  displayMode,
  feedbackAction,
  resultContext,
}: Props) {
  const normalizedDisplayMode = normalizeDisplayMode(displayMode);
  const result = data.result;
  const hasRows = Object.values(result?.sections ?? {}).some(
    (rows) => rows?.length,
  );
  if (!hasRows || data.result_status !== "ok") {
    return (
      <NoResultDisplay
        reason={
          data.result_status === "ok" ? "empty_sections" : data.result_reason
        }
        status={data.result_status}
        metadata={result?.metadata}
        notes={[...data.notes, ...(result?.notes ?? [])]}
        caveats={[...data.caveats, ...(result?.caveats ?? [])]}
        feedbackAction={feedbackAction}
        resultContext={resultContext}
        displayMode={normalizedDisplayMode}
        currentThrough={data.current_through}
      />
    );
  }

  const theme = resolveScopedTeamTheme(result.metadata);
  const views: readonly PatternConfig[] = patterns.length
    ? patterns
    : [{ type: "fallback_table" }];

  return (
    <section
      aria-label="Query result"
      className={theme ? styles.teamThemedResultArea : undefined}
      data-team-theme={theme?.team.teamAbbr}
      style={theme?.styleVars as CSSProperties | undefined}
    >
      <ResultShell>
        {views.map((pattern, index) => (
          <PatternBlock
            key={`${pattern.type}-${index}`}
            data={data}
            pattern={pattern}
            displayMode={normalizedDisplayMode}
            afterHero={index === 0 ? resultContext : null}
          />
        ))}
      </ResultShell>
    </section>
  );
}

interface PatternBlockProps {
  data: QueryResponse;
  pattern: PatternConfig;
  displayMode: DisplayMode;
  afterHero?: ReactNode;
}

function PatternBlock({
  data,
  pattern,
  displayMode,
  afterHero,
}: PatternBlockProps) {
  switch (pattern.type) {
    case "membership":
      return <MembershipResult data={data} afterHero={afterHero} />;
    case "entity_summary":
      return (
        <EntitySummaryResult
          data={data}
          sectionKey={pattern.sectionKey}
          afterHero={afterHero}
        />
      );
    case "game_log":
      return (
        <GameLogResult
          data={data}
          sectionKey={pattern.sectionKey}
          summaryKey={pattern.summaryKey}
          fallbackSectionKey={pattern.fallbackSectionKey}
          mode={pattern.mode}
          metricKey={pattern.metricKey}
          preserveOrder={pattern.preserveOrder}
          showSummaryStrip={pattern.showSummaryStrip}
          rawDetailTitle={pattern.rawDetailTitle}
          detailSectionKeys={pattern.detailSectionKeys}
          collapseToDetail={pattern.collapseToDetail}
          displayMode={displayMode}
          afterHero={afterHero}
        />
      );
    case "leaderboard":
      return (
        <LeaderboardResult
          layout={pattern.layout}
          data={data}
          sectionKey={pattern.sectionKey}
          metricKey={pattern.metricKey}
          metricLabel={pattern.metricLabel}
          sentenceMetricLabel={pattern.sentenceMetricLabel}
          valueSuffix={pattern.valueSuffix}
          verb={pattern.verb}
          afterHero={afterHero}
        />
      );
    case "top_performances":
      return (
        <TopPerformancesResult
          data={data}
          sectionKey={pattern.sectionKey}
          subject={pattern.subject}
          afterHero={afterHero}
        />
      );
    case "rolling_stretch":
      return (
        <RollingStretchResult
          data={data}
          sectionKey={pattern.sectionKey}
          afterHero={afterHero}
        />
      );
    case "split":
      return (
        <SplitResult
          data={data}
          sectionKey={pattern.sectionKey}
          summaryKey={pattern.summaryKey}
          subject={pattern.subject}
          bucketKey={pattern.bucketKey}
          splitLabelOverride={pattern.splitLabelOverride}
          primaryDetailTitle={pattern.primaryDetailTitle}
          summaryDetailTitle={pattern.summaryDetailTitle}
          afterHero={afterHero}
        />
      );
    case "streak":
      return (
        <StreakResult
          data={data}
          sectionKey={pattern.sectionKey}
          afterHero={afterHero}
        />
      );
    case "playoff_history":
      return (
        <PlayoffHistoryResult
          data={data}
          mode={pattern.mode}
          afterHero={afterHero}
        />
      );
    case "comparison":
      return (
        <ComparisonResult
          data={data}
          subject={pattern.subject}
          headToHead={pattern.headToHead}
          afterHero={afterHero}
        />
      );
    case "record":
      return (
        <RecordResult data={data} mode={pattern.mode} afterHero={afterHero} />
      );
    case "fallback_table":
      return <FallbackTableResult data={data} afterHero={afterHero} />;
    default:
      // Exhaustiveness fallback: future PatternConfig variants safely
      // render through the fallback until their pattern is wired in.
      return <FallbackTableResult data={data} afterHero={afterHero} />;
  }
}
