import AnswerCard from "./AnswerCard";
import { playerName as directoryPlayer } from "../../lib/search";
import { shareableLog } from "./logSource";
import { GameLog } from "./Games";
import { LinkedEvidence } from "./LinkedAnswer";
import GameHint from "./GameHint";
import AnswerChart from "./AnswerChart";
import useSampleEvidence, {
  sampleTrends,
  seriesSource,
} from "./useSampleEvidence";
import { answerFor } from "./answer";
import { canLogTies, tiedGames } from "./tiedGames";
import RetryButton from "../RetryButton";
import { GameListShare } from "./Share";
import useGameLogs, { useLogPages } from "./useGameLogs";
import { readAppearances, studyLog } from "./studyGames";
import StudyLog, { SubjectLog } from "./StudyLog";
import { BoardHeadline } from "./BoardHeadline";
import { cutoffLabel } from "./gameScope";
import type { SearchStep } from "../../hooks/useSearch";
import { groupName } from "./studyContext";
import AnswerHeadline from "./AnswerHeadline";
import { ContextLog } from "./ExpandableLog";
import CoverageNote from "./CoverageNote";
import { gamePrompts } from "./prompts";
import { Sheet } from "./Controls";
import usePresentation from "../../hooks/usePresentation";
import useGroupTable, { useGroupSource } from "./useGroupTable";
import { Settings } from "../../hooks/preferences";
import { cardText } from "./cardText";
import { planStudy, scopedSplit, observedSplit } from "./presentation";
import SplitHeadline from "./SplitHeadline";
import { studyEvidenceTitle } from "./studyStory";
import { rankAnswer } from "./rankAnswer";
import FormatMenu from "./FormatMenu";

import {
  useContext,
  useMemo,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import type { Identity, SearchResult, ResolvedRequest } from "../../api/study";
import type { Identities, SearchPage } from "../../api/search";
import { countData } from "../../lib/collection";
import {
  readable,
  emptyPlayerRank,
  emptySubject,
  studyIdentities,
  studyDirectory,
  studyTitle,
  singleRating,
  playerRatings,
} from "../../lib/studies";
import { FullSelection } from "../ResultActions";
import PageActions from "../PageActions";
import GameAnswer, { GameHeadline } from "../results/patterns/GameAnswer";
import StudyAnswer from "../study/StudyAnswer";
import AnswerQuestion from "./AnswerQuestion";
import Icon from "./Icon";
import StudyHeadline from "./StudyHeadline";
import { useIdentities } from "../builder/inputs";
import { missedGames } from "../../lib/missedGames";
import QuickStudy from "./QuickStudy";
import { PairEditor } from "../DeferredEditors";
import Matchups, { MatchupHeadline } from "./Matchups";
import QuickBoard from "./QuickBoard";
import FollowUp from "./FollowUp";
import { gameChanges, studyChanges } from "./refine";

type Props = {
  presentation?: object;
  result: SearchResult;
  focusIdentity?: Identity;
  fieldNames?: Identities;
  wording: string;
  english?: string;
  onOpen: (page: SearchPage) => void;
  onPage: (page: SearchPage) => void;
  refresh?: () => void;
  ask: (query: string) => void;
  apply: (q: ResolvedRequest) => void;
  back?: () => void;
  edit: (draft?: ResolvedRequest) => void;
  bookmarked: boolean;
  save: () => void;
  manage: ReactNode;
  steps: SearchStep[];
};
function nameTargets(answer: SearchResult, rankMissing: boolean) {
  if (!("view" in answer)) return {};
  // Ungrouped counts and empty focused rankings have no row label.
  // Prefer the name from the preceding edit over a new directory read.
  const emptyRank = rankMissing ? emptyPlayerRank(answer) : undefined;
  const lookup = emptyRank ?? missedGames(answer.request);
  // Empty studies have no rows from which to read the requested names.
  const first = answer.request.stages[0];
  const absentPair =
    first?.kind === "games" && first.opposed && !answer.rows.length
      ? first
      : undefined;
  const directory = lookup?.source ?? absentPair;
  const stage = answer.request.stages.find((s) => s.name === answer.view);
  const cached =
    stage?.kind === "games" &&
    (stage.steps?.length ||
      stage.window?.after?.length ||
      !answer.rows.length ||
      (stage.player_ids?.length ?? 0) > answer.group_count)
      ? stage
      : stage?.kind === "match" &&
          !answer.rows.length &&
          first?.kind === "games"
        ? first
        : undefined;
  // Cold opens can already name players from this edition even when
  // filtering, paging or aggregation kept them out of the visible rows.
  const bound = answer.generation ? answer.identities : undefined;
  const hasNames = lookup
    ? !!directoryPlayer(bound, lookup.player)
    : !!absentPair?.player_ids?.every((id) => directoryPlayer(bound, id));
  return {
    lookup,
    directory,
    cached,
    hasNames,
    emptyId: emptyRank?.player ?? emptySubject(answer),
    absentIds: absentPair?.player_ids,
  };
}

export default function Research({
  result,
  presentation = result,
  focusIdentity,
  fieldNames,
  wording,
  english,
  onOpen,
  onPage,
  refresh,
  ask,
  apply,
  back,
  edit,
  bookmarked,
  save,
  manage,
  steps,
}: Props) {
  // Decide from the initial ranking. A later sort, Find or full export
  // can finish a collection but should never replace the active view.
  const [rankingOnly, showRanking] = usePresentation(
    result,
    "rankingOnly",
    false,
  );
  const inlineTie = !rankingOnly && !("view" in result) && canLogTies(result);
  const source = useGroupSource(result, inlineTie && !!result.has_more);
  const answer = source.canonical;
  const [panel, open] = useState("");
  const { lookup, directory, cached, hasNames, emptyId, absentIds } = useMemo(
    () => nameTargets(answer, !english && !focusIdentity),
    [answer, english, focusIdentity],
  );
  const { names: loaded } = useIdentities(
    directory ?? cached,
    directory && !hasNames ? true : cached ? "cached" : false,
    answer.generation,
  );
  const names = useMemo(
    () =>
      "view" in answer
        ? studyDirectory(answer, loaded ?? fieldNames)
        : undefined,
    [answer, loaded, fieldNames],
  );
  const playerName = directoryPlayer(names, lookup?.player);
  // The card and all its projections follow the canonical population.
  // Changing the visible page, chart, style or evidence does not rebuild
  // its standings or reinterpret the sorted rows.
  const overview = useMemo(() => {
    if (!("view" in answer)) return;
    const person = directoryPlayer(names, emptyId);
    const label =
      emptyId && person
        ? { keys: { player: emptyId }, labels: { player: person } }
        : focusIdentity;
    return (
      absentIds?.flatMap((id) => {
        const name = directoryPlayer(names, id);
        return name ? [{ keys: { player: id }, labels: { player: name } }] : [];
      }) ?? studyIdentities(answer, label)
    );
  }, [answer, emptyId, focusIdentity, absentIds, names]);
  const { plan, split, facts } = useMemo(() => {
    const plan =
      "view" in answer ? planStudy(answer, overview, names) : undefined;
    const split =
      "view" in answer
        ? undefined
        : (scopedSplit(answer) ?? observedSplit(answer));
    return {
      plan,
      split,
      facts: plan?.answer ?? split?.plan.answer ?? answerFor(answer),
    };
  }, [answer, overview, names]);
  const context = facts.zero?.contextLog;
  const table = useGroupTable(
    source,
    facts.tableOrder,
    onPage,
    refresh ?? (() => apply(result.request)),
  );
  const collectingTies = inlineTie && !table.full;
  const r = table.current;
  const study = "view" in r;
  const sourceView = plan?.story?.sourceView;
  const games =
    "view" in answer ? studyLog(answer, plan?.story, facts) : undefined;
  const verified = facts.gameSamples;
  const confirmed = verified?.observed;
  const ties = inlineTie && !("view" in answer) ? tiedGames(answer) : undefined;
  const performance = verified?.performance;
  const direct =
    !("view" in answer) &&
    (confirmed ?? performance ?? verified?.period ?? verified?.streak);
  const shareable = confirmed ?? performance ?? (facts.streak && direct);
  const gameLog = direct || ties;
  const subjectLogs = useGameLogs(result, undefined, gameLog, facts.lists);
  const ranked = ties ?? performance;
  const log = ranked && subjectLogs.logs[ranked.label];
  const rankedGames = log?.games ?? log?.partial;
  const list =
    direct && direct.result.request.calculation === "games"
      ? direct
      : undefined;
  const evidence = useLogPages(
    study ? result : result.rows,
    readAppearances,
    games?.initial ? undefined : games,
    undefined,
    games?.initial ? { [games.label]: { games: games.initial } } : undefined,
  );
  const club =
    study && facts.rows.length === 1 && facts.rows[0].art.team
      ? facts.rows[0].art
      : undefined;
  const samples = useSampleEvidence(
    facts,
    result,
    subjectLogs,
    evidence,
    refresh ?? (() => apply(r.request)),
    onOpen,
  );
  const plotSample = games ?? direct;
  const series =
    samples?.plots ??
    (plotSample &&
    facts.complete &&
    facts.whole &&
    facts.rows.length === 1 &&
    (facts.rows[0].games ?? 0) > 0 &&
    facts.rows[0].certain &&
    (!study ||
      facts.purpose === "single" ||
      plan?.story?.gameSample?.pool ||
      (facts.frequency && games?.frequency))
      ? [
          seriesSource(
            plotSample,
            subjectLogs,
            evidence,
            refresh ?? (() => apply(r.request)),
            plan?.standalone ?? wording,
          ),
        ]
      : []);
  // A single appearance supports a file. It cannot establish a trend.
  const files = series.filter(shareableLog);
  const plots =
    facts.ranking || facts.listing
      ? sampleTrends(facts, series)
      : samples || facts.canTrend
        ? series
        : [];
  const oneGame =
    facts.presenceLogs && facts.rows.length === 1 && facts.rows[0].games === 1;
  const chartable =
    facts.layout !== "conflict" &&
    !oneGame &&
    ((facts.series && answer.group_count > 1) ||
      (!!facts.report && !!facts.comparison) ||
      !!facts.league ||
      !!facts.listing?.chart ||
      !!facts.matched?.chart ||
      !!facts.ranking?.chart ||
      !!facts.matchup?.chart ||
      !!facts.tally?.chart ||
      facts.field?.chart ||
      (!facts.selected && plots.length > 0) ||
      (!facts.ranking &&
        samples &&
        facts.measures.some((c) =>
          facts.ordered.some((x) => !x.values[c.key].uncertain),
        )));
  const [showStats, toggleStats] = usePresentation(result, "studyLine", false);
  const summary =
    facts.inspection?.title ??
    (english
      ? wording
      : facts.selected
        ? [
            facts.selected.who,
            ...facts.selected.readings.map((f) => f.unit),
            facts.selected.heading,
          ].join(" · ")
        : (facts.matchup?.caption ??
          facts.matched?.standalone ??
          facts.linked?.caption ??
          facts.bounded?.caption ??
          facts.emptyScope ??
          facts.streak?.title ??
          facts.series?.standalone ??
          facts.observed?.searchLabel ??
          facts.league?.standalone ??
          facts.listing?.standalone ??
          facts.focus?.caption ??
          (facts.ranking && "caption" in facts.ranking
            ? facts.ranking.caption
            : undefined) ??
          facts.ranking?.standalone ??
          facts.field?.standalone ??
          facts.comparisonText?.caption ??
          (study
            ? plan?.standalone && !lookup
              ? plan.standalone
              : studyTitle(r.request, overview, playerName)
            : wording)));
  const show = (k: string) => open(panel === k ? "" : k);
  const close = () => open("");
  const pairEditor = !study && r.request.matchup && (
    <Sheet title="Quick edit" close={close}>
      <div className="sheetBody">
        <PairEditor
          initial={r.request}
          identities={r.identities}
          run={(next) => {
            close();
            apply(next);
          }}
          busy={false}
        />
      </div>
    </Sheet>
  );
  const nested =
    r.drill != null || (study && r.request.stages.at(-1)?.name !== r.view);
  const { prefs, accent } = useContext(Settings);
  const team =
    facts.pool?.reference.team ??
    facts.summary?.first?.art.team ??
    facts.matchup?.mark?.abbr ??
    (facts.inspection
      ? facts.inspection.x.art.team
      : facts.selected
        ? facts.selected.art.team
        : facts.zero?.art
          ? facts.zero.art.team
          : facts.ranking?.tied === 1
            ? facts.ranking.entries[0].x.art.team
            : facts.team);
  const colors = {
    "--ink": accent(typeof team === "string" ? team : undefined),
  } as CSSProperties;
  const [card, choose] = usePresentation(presentation, "card", prefs.card);
  function tools(definition?: ReactNode) {
    return (
      <div className="researchTools">
        {samples?.content}
        <div className="explore optionalTools" style={colors}>
          {chartable && (
            <button
              aria-expanded={panel === "chart"}
              onClick={() => {
                if (
                  facts.series &&
                  !facts.whole &&
                  panel !== "chart" &&
                  !table.pending
                )
                  table.expandRows();
                show("chart");
              }}
            >
              <Icon name="chart" size={15} />{" "}
              {panel === "chart" ? "Hide" : "Show"} chart
            </button>
          )}
          <button
            aria-expanded={panel === "counted"}
            onClick={() => show("counted")}
          >
            <Icon name="info" size={15} /> What counted?
          </button>
          <button
            data-follow
            onClick={() => show("follow")}
            aria-expanded={panel === "follow"}
          >
            <Icon name="follow" size={16} /> Follow up
          </button>
        </div>
        {panel === "chart" && chartable && (
          <div className="explore" style={colors}>
            {facts.series && !facts.whole ? (
              <p role="status">
                {table.pending
                  ? "Waiting for all game dates and values."
                  : "Load all games to see this chart."}
              </p>
            ) : (
              <AnswerChart
                answer={facts}
                plots={plots}
                inspect={(drill) =>
                  onOpen({
                    request: answer.request,
                    generation: answer.generation,
                    drill,
                    page_size: answer.page_size,
                    ...("view" in answer ? { view: answer.view } : {}),
                  })
                }
              />
            )}
          </div>
        )}
        {panel === "counted" &&
          direct &&
          direct.result.request.sequence === "longest" && (
            <p>
              If streaks tie for longest, the games shown are from the most
              recent one.
            </p>
          )}
        {panel === "counted" &&
          (plan?.story?.gameSample || plan?.answer.single) &&
          definition && <p>{plan.standalone}</p>}
        {panel === "counted" && facts.linked?.method && (
          <p>{facts.linked.method}</p>
        )}
        {panel === "counted" &&
          (definition ||
            (!study && r.matchup && (
              <section className="subpanel">
                <h3>What counted?</h3>
                <p>
                  {r.matchup.finals} finals in scope · {r.matchup.eligible}{" "}
                  verified games counted · {r.matchup.excluded ?? 0} excluded ·{" "}
                  {r.matchup.unresolved} unresolved.
                </p>
                <p>
                  Both teams must report the same game with opposite results.
                  Each meeting counts once.
                </p>
                {r.notes.map((n) => (
                  <p key={n}>{n}</p>
                ))}
              </section>
            )))}
        <div className="explore">
          {panel === "follow" &&
            (study ? (
              <FollowUp
                current={r.request}
                close={close}
                changes={(text) => studyChanges(r.request, text)}
                apply={apply}
                edit={() => show("quick")}
                examples={
                  singleRating(r.request)
                    ? [
                        ...playerRatings.map(([, label]) => label),
                        "Last season",
                        "Playoffs",
                      ]
                    : missedGames(r.request)
                      ? ["Wins only", "Road games", "Last season", "Playoffs"]
                      : [
                          "Wins only",
                          "Road games",
                          "Remove the minimum",
                          "Top 5",
                        ]
                }
              />
            ) : (
              <FollowUp
                current={r.request}
                close={close}
                changes={(text) => gameChanges(r.request, text)}
                apply={apply}
                edit={() => show("quick")}
                examples={
                  r.request.matchup?.kind === "frequency"
                    ? [
                        "At least 5 more",
                        r.request.group_by === "team"
                          ? "Combined"
                          : "All games",
                        r.request.group_by === "team"
                          ? "Last season"
                          : "By team",
                        "Exclude ties",
                        "Playoffs",
                      ]
                    : r.request.matchup
                      ? ["Last season", "Playoffs", "Top 10 teams"]
                      : gamePrompts(r.request)
                }
              />
            ))}
        </div>
      </div>
    );
  }
  return (
    <div
      className="researchPage"
      data-empty={countData(r).total === 0 || undefined}
    >
      <div className="explore">
        <AnswerQuestion
          title={summary}
          english={english}
          request={r.request}
          editing={panel === "question"}
          change={() => show("question")}
          quick={() => show("quick")}
          edit={() => edit()}
          back={back}
          ask={ask}
        />
        {panel === "quick" &&
          (pairEditor ||
            (study ? (
              <QuickStudy
                initial={r.request}
                overview={overview}
                view={r.view}
                apply={apply}
                edit={edit}
                cancel={close}
              />
            ) : (
              <QuickBoard result={r} apply={apply} edit={edit} cancel={close} />
            )))}
      </div>
      <div className="layout" style={colors}>
        <div className="explore" style={colors}>
          <AnswerCard
            result={r}
            className={
              "answerCard researchCard " +
              (split || facts.provisional?.split || facts.layout === "dimension"
                ? "splitCard "
                : "") +
              card
            }
          >
            {"view" in answer ? (
              <StudyHeadline
                result={answer}
                plan={plan}
                club={club}
                wording={summary}
                playerName={playerName}
                style={card}
              />
            ) : confirmed ? (
              <BoardHeadline
                answer={facts}
                result={answer}
                columns={facts.gameColumns ?? []}
                style={card}
                heading=""
                total={answer.group_count}
              />
            ) : split ? (
              <>
                <SplitHeadline
                  plan={split.plan}
                  card={card}
                  scope={split.scope}
                />
                {split.plan.notes.map((n) => (
                  <p className="note" key={n}>
                    {n}
                  </p>
                ))}
                {!!answer.excluded && (
                  <p className="note">
                    {answer.complete
                      ? answer.excluded + " excluded. Verified games shown."
                      : "Partial coverage · " +
                        answer.excluded +
                        " " +
                        (answer.excluded === 1 ? "game has" : "games have") +
                        " unresolved conditions. The averages could change."}
                  </p>
                )}
              </>
            ) : answer.matchup && answer.drill == null ? (
              <MatchupHeadline
                result={answer}
                plan={facts.matchup}
                style={card}
              />
            ) : facts.zero ? (
              <AnswerHeadline answer={facts} style={card} apply={apply} />
            ) : (
              <GameHeadline
                answer={facts}
                result={answer}
                style={card}
                performance={performance && rankedGames?.[0]}
              />
            )}
            {card === "Context" &&
              !facts.field &&
              !facts.listing &&
              !facts.streak &&
              !(
                facts.ranking &&
                ("participation" in facts.ranking || facts.purpose === "streak")
              ) &&
              !facts.empty &&
              !study &&
              !r.matchup &&
              r.qualified.performances !== r.matched.performances && (
                <div className="differences">
                  {direct && r.request.sequence ? (
                    <>
                      {r.matched.performances} games met the{" "}
                      {r.request.steps.length === 1
                        ? "condition"
                        : "conditions"}{" "}
                      overall
                    </>
                  ) : (
                    <>
                      {r.qualified.performances} qualifying of{" "}
                      {r.matched.performances} matched
                    </>
                  )}
                </div>
              )}
            {!facts.ranking &&
              !facts.observed?.ranked &&
              !facts.population?.empty &&
              facts.shooting?.absence && (
                <p className="note">{facts.shooting.absence}</p>
              )}
            <CoverageNote result={r} />
            <footer>
              <small>{cardText(cutoffLabel(r))}</small>
              <button
                aria-label="Save query"
                aria-pressed={bookmarked}
                onClick={save}
              >
                <Icon name="bookmark" filled={bookmarked} />
              </button>
              <button
                aria-label="Share"
                disabled={table.pending}
                aria-expanded={panel === "share"}
                onClick={() => show("share")}
              >
                <Icon name="share" />
              </button>
              <button
                aria-label="More options"
                aria-expanded={panel === "more"}
                onClick={() => show("more")}
              >
                <Icon name="more" />
              </button>
            </footer>
            {panel === "share" &&
              (list ? (
                <GameListShare
                  item={list}
                  source={subjectLogs}
                  english={english}
                  wording={wording}
                  close={close}
                />
              ) : countData(r).total > 0 || facts.tally?.emptyScope ? (
                <FullSelection
                  collection={table.collection}
                  result={table.selection}
                  originalPage={r}
                  rankedGames={rankedGames}
                  logs={
                    files.length
                      ? { series: files }
                      : shareable
                        ? {
                            samples: [shareable],
                            source: subjectLogs,
                            refresh: refresh ?? (() => apply(r.request)),
                          }
                        : undefined
                  }
                  playerName={playerName}
                  studyPlan={!lookup ? plan : undefined}
                  answer={facts}
                  selfContainedCard={
                    !!facts.layout ||
                    !!samples ||
                    ("view" in answer
                      ? !!plan?.story || !!plan?.scope
                      : !!verified?.bounds ||
                        !!verified?.unavailablePeriod ||
                        !!direct ||
                        (answer.drill != null &&
                          ["game", "selection"].includes(
                            facts.finding?.kind ?? "",
                          )) ||
                        (answer.drill == null &&
                          (!!split ||
                            !!facts.finding ||
                            !!answer.matchup ||
                            !!rankAnswer(answer, answer.unit) ||
                            (!!answer.request.period &&
                              answer.request.calculation === "total" &&
                              answer.group_count === 1 &&
                              !!answer.rows[0]?.evidence?.value_ranges[
                                answer.period_measure ?? ""
                              ]))))
                  }
                  english={nested ? undefined : english}
                  close={close}
                />
              ) : (
                <div className="subpanel">
                  <PageActions
                    result={r}
                    description={facts.emptyScope}
                    facts={facts}
                  />
                  <button onClick={close}>Close</button>
                </div>
              ))}
            {panel === "more" && (
              <FormatMenu
                summary={summary}
                steps={steps}
                close={close}
                quick={() => show("quick")}
                back={back}
                edit={() => edit()}
                manage={manage}
                card={card}
                style={choose}
              >
                <div className="optionRows">
                  <button type="button" onClick={() => show("question")}>
                    Edit question <Icon name="edit" size={15} />
                  </button>
                </div>
                <h3>Current page</h3>
                <PageActions
                  result={r}
                  description={facts.emptyScope}
                  facts={facts}
                />
              </FormatMenu>
            )}
          </AnswerCard>
        </div>
        <div className="researchEvidence">
          {context && (
            <div className="explore" style={colors}>
              <ContextLog
                item={context}
                refresh={refresh ?? (() => apply(r.request))}
              />
            </div>
          )}
          {collectingTies && (
            <div className="explore">
              <div className="spread" role="status">
                {table.collection.error || "Checking the tied games…"}
                {table.collection.changed ? (
                  <button
                    type="button"
                    onClick={refresh ?? (() => apply(result.request))}
                  >
                    Run on latest data
                  </button>
                ) : (
                  table.collection.error && (
                    <RetryButton
                      until={table.collection.retryAt}
                      onClick={() => table.collection.more()}
                    />
                  )
                )}
                <button
                  type="button"
                  onClick={() => {
                    table.collection.pause();
                    showRanking(true);
                  }}
                >
                  Show ranking
                </button>
              </div>
            </div>
          )}
          {!("view" in answer) && facts.selected?.games && (
            <div className="explore singleLog" style={colors}>
              <GameLog
                result={answer}
                games={facts.selected.games}
                metric={facts.selected.metric}
              />
            </div>
          )}
          {gameLog && (
            <div className="explore" style={colors}>
              <SubjectLog
                item={gameLog}
                source={subjectLogs}
                open={showStats}
                show={() => toggleStats(!showStats)}
                refresh={refresh ?? (() => apply(r.request))}
              />
            </div>
          )}
          {games && (
            <div className="explore" style={colors}>
              <StudyLog
                item={games}
                source={evidence}
                caption={plan?.standalone ?? summary}
                open={showStats}
                show={() => toggleStats(!showStats)}
                refresh={refresh ?? (() => apply(r.request))}
              />
            </div>
          )}
          {study &&
            (!facts.empty || !!r.rows.length || r.stages.length > 1) &&
            (!games || showStats) &&
            (r.group_count > 0 || r.stages.length > 1 || !plan?.story) && (
              <div className="explore studyHeading" style={colors}>
                {sourceView ? (
                  <button
                    className="sourceView"
                    type="button"
                    onClick={() =>
                      onOpen({
                        request: r.request,
                        generation: r.generation,
                        view: sourceView.name,
                        page_size: r.page_size,
                      })
                    }
                  >
                    {sourceView.label} <Icon name="forward" size={16} />
                  </button>
                ) : (
                  <>
                    <div>
                      <h3>
                        {(facts.inspection &&
                          "Game log · " + facts.inspection.size) ??
                          (facts.linked && "Game logs") ??
                          (facts.bounded && "Possible ranges") ??
                          (facts.provisional?.source && "Game log") ??
                          facts.listing?.heading ??
                          facts.matched?.heading ??
                          facts.ranking?.heading ??
                          (facts.series ? "By game" : undefined) ??
                          facts.field?.heading ??
                          facts.splitLabels?.heading ??
                          facts.single?.tableTitle ??
                          (facts.provisional?.histories
                            ? "Possible samples"
                            : undefined) ??
                          plan?.story?.tableTitle ??
                          studyEvidenceTitle(r)}
                      </h3>
                      {(samples ||
                        facts.bounded ||
                        facts.series ||
                        (facts.listing && !r.support) ||
                        facts.field ||
                        facts.ranking ||
                        ((facts.provisional?.histories ||
                          facts.provisional?.outcomes) &&
                          !r.support &&
                          !games)) && <GameHint answer={facts} />}
                    </div>
                    {table.headerTools}
                  </>
                )}
                {r.stages.length > 1 && (
                  <button
                    type="button"
                    aria-label="Research steps"
                    aria-expanded={panel === "steps"}
                    onClick={() => show("steps")}
                  >
                    <span className="stepPrefix">Research </span>steps{" "}
                    <span aria-hidden="true">
                      {panel === "steps" ? "−" : "+"}
                    </span>
                  </button>
                )}
              </div>
            )}
          {study && panel === "steps" && (
            <div className="explore">
              <nav className="stepList" aria-label="Inspect analysis steps">
                {r.stages.map((s, i) => (
                  <button
                    key={s.name}
                    aria-current={s.name === r.view ? "step" : undefined}
                    disabled={s.name === r.view && r.drill == null}
                    onClick={() =>
                      onOpen({
                        request: r.request,
                        generation: r.generation,
                        view: s.name,
                        page_size: r.page_size,
                      })
                    }
                  >
                    <span>{i + 1}</span>
                    <b>{facts.stageLabels?.get(s.name) ?? readable(s.name)}</b>
                    <small>
                      {groupName(s.keys, s.groups)}
                      {s.complete ? "" : " · Partial"}
                    </small>
                    <Icon
                      name={
                        s.name === r.view && r.drill == null
                          ? "tick"
                          : "forward"
                      }
                      size={15}
                    />
                  </button>
                ))}
              </nav>
            </div>
          )}
          {study && facts.bounded && (
            <LinkedEvidence
              pair={facts.bounded}
              onSource={(view) =>
                onOpen({
                  request: r.request,
                  generation: r.generation,
                  view,
                  drill: 0,
                  page_size: r.page_size,
                })
              }
            />
          )}
          {study && facts.linked && samples && (
            <LinkedEvidence pair={facts.linked} controls={samples.controls} />
          )}
          {study ? (
            <StudyAnswer
              answer={facts}
              sampleControls={facts.linked ? undefined : samples?.controls}
              hideTable={
                ((!!facts.bounded || (!!facts.linked && !!samples)) &&
                  panel !== "steps") ||
                (!!facts.empty && !r.rows.length) ||
                (!!games && !showStats) ||
                (!!sourceView && panel !== "steps")
              }
              milestone={plan?.story?.milestone}
              possibleGames={plan?.story?.possibleGames}
              scrollOwner={result}
              result={r}
              allRecords={
                table.full && "view" in answer
                  ? answer.support?.records
                  : undefined
              }
              onOpen={onOpen}
              onPage={table.move}
              tableTools={table.controls}
              highlight={table.highlight}
              tools={tools}
            />
          ) : r.matchup && r.drill == null ? (
            <>
              <Matchups
                result={r}
                plan={facts.matchup}
                apply={apply}
                onPage={onPage}
              />
              {tools()}
            </>
          ) : (
            <GameAnswer
              answer={facts}
              sampleControls={samples?.controls}
              rankedGames={rankedGames}
              hideTable={
                collectingTies ||
                !!facts.selected?.games ||
                !!list ||
                (!!direct && !showStats) ||
                (!!ties &&
                  !showStats &&
                  (!!rankedGames || (!subjectLogs.stale && !log?.error)))
              }
              scrollOwner={result}
              selection={
                !("view" in table.selection) && table.full
                  ? table.selection
                  : undefined
              }
              result={r}
              onOpen={onOpen}
              onPage={table.move}
              tableTools={table.controls}
              highlight={table.highlight}
              headerTools={table.headerTools}
              sorting={table.sorting}
              tools={tools}
            />
          )}
        </div>
      </div>
    </div>
  );
}
