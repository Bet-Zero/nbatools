import { canLogTies, tiedGames } from "./tiedGames";
import RetryButton from "../RetryButton";
import { GameListShare } from "./Share";
import useGameLogs, { useLogPages } from "./useGameLogs";
import { readAppearances, studyLog, studyClub } from "./studyGames";
import StudyLog, { SubjectLog } from "./StudyLog";
import { leagueLine } from "./leagueLine";
import { periodBounds } from "./periodBounds";
import { BoardHeadline } from "./BoardHeadline";
import { requestedColumns } from "./boardColumns";
import {
  observedSample,
  periodSample,
  streakSample,
  gameSample,
} from "./singleSample";
import { shortDate } from "./gameScope";
import { shootingRank } from "../../lib/shooting";
import type { SearchStep } from "../../hooks/useSearch";
import { groupName } from "./studyContext";
import SingleHero from "./SingleHero";
import { ContextLog } from "./ExpandableLog";
import { emptyContext, noGames } from "./noGames";
import CoverageNote from "./CoverageNote";
import { gamePrompts } from "./prompts";
import { Sheet } from "./Controls";
import usePresentation from "../../hooks/usePresentation";
import useGroupTable from "./useGroupTable";
import { Settings } from "../../hooks/preferences";
import { cardText } from "./cardText";
import {
  planGame,
  planStudy,
  scopedSplit,
  observedSplit,
} from "./presentation";
import SplitHeadline from "./SplitHeadline";
import { studyEvidenceTitle } from "./studyStory";
import { rankAnswer } from "./rankAnswer";
import FormatMenu from "./FormatMenu";
import { sampleTeam } from "./artwork";
import {
  useContext,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import type { Identity, SearchResult, ResolvedRequest } from "../../api/study";
import type { SearchPage } from "../../api/search";
import { countData } from "../../lib/collection";
import {
  readable,
  emptyPlayerRank,
  studyIdentities,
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
export default function Research({
  result,
  presentation = result,
  focusIdentity,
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
  const table = useGroupTable(
    result,
    onPage,
    refresh ?? (() => apply(result.request)),
    inlineTie && !!result.has_more,
  );
  const collectingTies = inlineTie && !table.full;
  const r = table.current;
  const answer = table.canonical;
  const shooting = shootingRank(answer);
  const [panel, open] = useState("");
  const study = "view" in r;
  const empty = !("view" in answer) && noGames(answer);
  const context = empty && !("view" in answer) && emptyContext(answer);
  // Ungrouped counts and empty focused rankings have no row label.
  // Prefer the name from the preceding edit over a new directory read.
  const emptyRank =
    study && !english && !focusIdentity ? emptyPlayerRank(r) : undefined;
  const lookup = study ? (emptyRank ?? missedGames(r.request)) : undefined;
  // Empty studies have no rows from which to read the requested names.
  const first = study ? r.request.stages[0] : undefined;
  const absentPair =
    first?.kind === "games" && first.opposed && !r.rows.length
      ? first
      : undefined;
  const directory = lookup?.source ?? absentPair;
  const { names } = useIdentities(directory, !!directory, r.generation);
  const playerName = names?.players.find((p) => p.id === lookup?.player)?.name;
  const label =
    emptyRank && playerName
      ? { keys: { player: emptyRank.player }, labels: { player: playerName } }
      : focusIdentity;
  const overview =
    absentPair?.player_ids
      ?.map((id) => names?.players.find((p) => p.id === id))
      .flatMap((p) =>
        p ? [{ keys: { player: p.id }, labels: { player: p.name } }] : [],
      ) ?? (study ? studyIdentities(r, label) : undefined);
  const plan = "view" in answer ? planStudy(answer, overview) : undefined;
  const sourceView = plan?.story?.sourceView;
  const games = "view" in answer ? studyLog(answer, plan?.story) : undefined;
  const confirmed = "view" in answer ? undefined : observedSample(answer);
  const ties = inlineTie && !("view" in answer) ? tiedGames(answer) : undefined;
  const performance = "view" in answer ? undefined : gameSample(answer);
  const direct =
    !("view" in answer) &&
    (confirmed ?? performance ?? periodSample(answer) ?? streakSample(answer));
  const shareable = confirmed ?? performance;
  const gameLog = direct || ties;
  const subjectLogs = useGameLogs(result, undefined, gameLog);
  const ranked = ties ?? performance;
  const log = ranked && subjectLogs.logs[ranked.label];
  const rankedGames = log?.games ?? log?.partial;
  const list =
    confirmed && confirmed.result.request.calculation === "games"
      ? confirmed
      : undefined;
  const evidence = useLogPages(
    study ? result : result.rows,
    readAppearances,
    games?.initial ? undefined : games,
    undefined,
    games?.initial ? { [games.label]: { games: games.initial } } : undefined,
  );
  const club = games
    ? studyClub(evidence.logs[games.label]?.games)
    : "view" in answer &&
        plan?.story?.gameSample &&
        !answer.has_more &&
        !answer.offset &&
        answer.support?.count === answer.support?.records.length
      ? studyClub(answer.support?.records)
      : undefined;
  const [showStats, toggleStats] = usePresentation(result, "studyLine", false);
  const split =
    "view" in answer
      ? undefined
      : (scopedSplit(answer) ?? observedSplit(answer));
  const summary =
    study && !english
      ? plan?.standalone && !lookup
        ? plan.standalone
        : studyTitle(r.request, overview, playerName)
      : wording;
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
    empty && empty.art
      ? empty.art.team
      : (games || club) &&
          (plan?.story?.gameSample?.stage.subject ?? "player") === "player"
        ? club?.team
        : "view" in answer
          ? answer.group_count === 1
            ? (answer.rows[0]?.context?.team_abbr ??
              answer.rows[0]?.labels?.team)
            : undefined
          : sampleTeam(answer.rows.map((row) => ({ row })));
  const colors = {
    "--ink": accent(typeof team === "string" ? team : undefined),
  } as CSSProperties;
  const [card, choose] = usePresentation(presentation, "card", prefs.card);
  function tools(definition?: ReactNode) {
    return (
      <div className="researchTools">
        <div className="explore" style={colors}>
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
        {panel === "counted" &&
          direct &&
          direct.result.request.sequence === "longest" && (
            <p>
              If streaks tie for longest, the games shown are from the most
              recent one.
            </p>
          )}
        {panel === "counted" && plan?.story?.gameSample && definition && (
          <p>{plan.standalone}</p>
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
          <article
            className={
              "answerCard researchCard " + (split ? "splitCard " : "") + card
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
                result={answer}
                columns={requestedColumns(answer)}
                style={card}
                heading=""
                total={answer.group_count}
              />
            ) : split ? (
              <>
                <SplitHeadline plan={split.plan} card={card} />
                <p className="note">
                  {cardText(split.scope.replace(/^(\d{4})-(\d{2})/, "$1–$2"))}
                </p>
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
              <MatchupHeadline result={answer} />
            ) : empty ? (
              <>
                {empty.who && empty.art && (
                  <SingleHero
                    who={empty.who}
                    art={empty.art}
                    tag={empty.tag}
                    readings={[{ value: "0", unit: empty.unit }]}
                  />
                )}
                <section className="emptyReply" data-card-content>
                  {!empty.who && <h2>{cardText(empty.title)}</h2>}
                  <p>
                    {cardText(
                      card === "Classic"
                        ? (context && context.sentence) || empty.sentence
                        : [empty.context, empty.scope].join(" · "),
                    )}
                  </p>
                  {!context && (
                    <button type="button" onClick={() => apply(empty.next)}>
                      {empty.action}
                    </button>
                  )}
                </section>
              </>
            ) : (
              <GameHeadline
                result={answer}
                style={card}
                performance={performance && rankedGames?.[0]}
              />
            )}
            {card === "Context" &&
              !study &&
              (r.matchup ||
                r.qualified.performances !== r.matched.performances) && (
                <div className="differences">
                  {r.matchup ? (
                    <>
                      {r.matchup.eligible} counted · {r.matchup.finals} finals ·{" "}
                      {r.matchup.unresolved} unresolved
                    </>
                  ) : direct && r.request.sequence ? (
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
            {shooting?.absence && <p className="note">{shooting.absence}</p>}
            <CoverageNote result={r} />
            <footer>
              <small>Through {shortDate(r.cutoff)}</small>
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
              ) : countData(r).total > 0 ? (
                <FullSelection
                  collection={table.collection}
                  result={table.selection}
                  originalPage={r}
                  rankedGames={rankedGames}
                  logs={
                    shareable
                      ? {
                          samples: [shareable],
                          source: subjectLogs,
                          refresh: refresh ?? (() => apply(r.request)),
                        }
                      : undefined
                  }
                  playerName={playerName}
                  studyPlan={!lookup ? plan : undefined}
                  selfContainedCard={
                    "view" in answer
                      ? !!plan?.story || !!plan?.scope
                      : !!leagueLine(answer) ||
                        !!periodBounds(answer) ||
                        !!direct ||
                        (answer.drill != null &&
                          ["game", "selection"].includes(
                            planGame(answer)?.kind ?? "",
                          )) ||
                        (answer.drill == null &&
                          (!!split ||
                            !!planGame(answer) ||
                            !!answer.matchup ||
                            !!rankAnswer(answer, answer.unit) ||
                            (!!answer.request.period &&
                              answer.request.calculation === "total" &&
                              answer.group_count === 1 &&
                              !!answer.rows[0]?.evidence?.value_ranges[
                                answer.period_measure ?? ""
                              ])))
                  }
                  english={nested ? undefined : english}
                  close={close}
                />
              ) : (
                <div className="subpanel">
                  <PageActions result={r} />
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
                <PageActions result={r} />
              </FormatMenu>
            )}
          </article>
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
                    <h3>{plan?.story?.tableTitle ?? studyEvidenceTitle(r)}</h3>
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
                    <b>{readable(s.name)}</b>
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
          {study ? (
            <StudyAnswer
              hideTable={
                (!!games && !showStats) || (!!sourceView && panel !== "steps")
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
              <Matchups result={r} apply={apply} onPage={onPage} />
              {tools()}
            </>
          ) : (
            <GameAnswer
              rankedGames={rankedGames}
              hideTable={
                collectingTies ||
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
