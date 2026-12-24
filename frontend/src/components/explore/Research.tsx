import usePresentation from "../../hooks/usePresentation";
import { Settings } from "../../hooks/preferences";
import { studyScale } from "./studyCard";
import { StyleChoices } from "./FormatMenu";
import { useContext, useState, type ReactNode } from "react";
import type { SearchResult, ResolvedRequest } from "../../api/study";
import type { SearchPage } from "../../api/search";
import { countData } from "../../lib/collection";
import { readable, studyTitle } from "../../lib/studies";
import { definitionText } from "../../lib/definitionText";
import { FullSelection } from "../ResultActions";
import PageActions from "../PageActions";
import GameAnswer, { GameHeadline } from "../results/patterns/GameAnswer";
import StudyAnswer from "../study/StudyAnswer";
import QueryBar from "../QueryBar";
import Icon from "./Icon";
import StudyHeadline from "./StudyHeadline";
import QuickStudy from "./QuickStudy";
import { PairEditor } from "./PairEditor";
import Matchups, { MatchupHeadline } from "./Matchups";
import QuickBoard from "./QuickBoard";
import { follow } from "./split";

type Props = {
  presentation?: object;
  result: SearchResult;
  wording: string;
  english?: string;
  onOpen: (page: SearchPage) => void;
  onPage: (page: SearchPage) => void;
  ask: (query: string) => void;
  apply: (q: ResolvedRequest) => void;
  back?: () => void;
  edit: () => void;
  bookmarked: boolean;
  save: () => void;
  manage: ReactNode;
  steps: { title: string; go: () => void }[];
};
export default function Research({
  result: r,
  presentation = r,
  wording,
  english,
  onOpen,
  onPage,
  ask,
  apply,
  back,
  edit,
  bookmarked,
  save,
  manage,
  steps,
}: Props) {
  const [panel, open] = useState("");
  const [draft, write] = useState(english ?? definitionText(r.request));
  const [text, type] = useState(""),
    [problem, fail] = useState("");
  const study = "view" in r;
  const summary = study && !english ? studyTitle(r.request, r.rows) : wording;
  const show = (k: string) => open(panel === k ? "" : k);
  const close = () => open("");
  const pairEditor = !study && r.request.matchup && (
    <PairEditor
      initial={r.request}
      identities={r.identities}
      run={apply}
      busy={false}
      cancel={close}
    />
  );
  const nested =
    r.drill != null || (study && r.request.stages.at(-1)?.name !== r.view);
  const { prefs } = useContext(Settings);
  const [card, choose] = usePresentation(presentation, "card", prefs.card);
  const canCompare = study && !!studyScale(r);
  const shown = card === "Comparison" && !canCompare ? "Classic" : card;
  function tools(definition?: ReactNode) {
    return (
      <div className="researchTools">
        <div className="explore">
          <button
            aria-expanded={panel === "counted"}
            onClick={() => show("counted")}
          >
            What counted?
          </button>
          <button
            onClick={() => show("follow")}
            aria-expanded={panel === "follow"}
          >
            <Icon name="follow" size={16} /> Follow up
          </button>
        </div>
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
            (pairEditor ||
              (study ? (
                <QuickStudy
                  initial={r.request}
                  view={r.view}
                  apply={apply}
                  edit={edit}
                  cancel={close}
                />
              ) : (
                <form
                  className="subpanel"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const next = follow(r.request, text);
                    if (next) apply(next);
                    else
                      fail(
                        "Choose an outcome or a measure, or edit all conditions in Guided.",
                      );
                  }}
                >
                  <label>
                    Follow up
                    <input
                      value={text}
                      onChange={(e) => type(e.target.value)}
                    />
                  </label>
                  <button>Apply</button>
                  <button type="button" onClick={edit}>
                    Guided search
                  </button>
                  {problem && <p role="alert">{problem}</p>}
                </form>
              )))}
        </div>
      </div>
    );
  }
  const label = study
    ? nested
      ? "Viewing " + readable(r.view)
      : "Analysis"
    : "Search";
  return (
    <div className="researchPage">
      <div className="explore">
        {panel === "question" ? (
          <>
            <QueryBar
              value={draft}
              onChange={write}
              onSubmit={ask}
              actionLabel="Search"
              disabled={false}
            />
            <button onClick={close}>Cancel</button>
          </>
        ) : (
          <div className="askLine">
            {back ? (
              <button aria-label="Previous answer" onClick={back}>
                <Icon name="back" />
              </button>
            ) : (
              <Icon name="search" size={18} />
            )}
            <button
              className="wording"
              title={summary}
              onClick={() => show("question")}
            >
              {summary}
            </button>
            <button aria-label="Quick edit" onClick={() => show("quick")}>
              <Icon name="edit" />
            </button>
          </div>
        )}
        {panel === "quick" &&
          (pairEditor ||
            (study ? (
              <QuickStudy
                initial={r.request}
                view={r.view}
                apply={apply}
                edit={edit}
                cancel={close}
              />
            ) : (
              <QuickBoard result={r} apply={apply} edit={edit} cancel={close} />
            )))}
      </div>
      <div className="layout">
        <div className="explore">
          <article className={"answerCard researchCard " + shown}>
            {study ? (
              <StudyHeadline result={r} wording={summary} style={shown} />
            ) : r.matchup && r.drill == null ? (
              <MatchupHeadline result={r} />
            ) : (
              <GameHeadline result={r} />
            )}
            {shown === "Context" && (
              <div className="differences">
                {study ? (
                  r.stages.map((s, i) => (
                    <div key={s.name}>
                      {i + 1}. {readable(s.name)} · {s.groups}{" "}
                      {s.groups === 1 ? "group" : "groups"}
                      {s.complete ? "" : " · Partial"}
                    </div>
                  ))
                ) : r.matchup ? (
                  <>
                    {r.matchup.eligible} counted · {r.matchup.finals} finals ·{" "}
                    {r.matchup.unresolved} unresolved
                  </>
                ) : (
                  <>
                    {r.qualified} qualifying of {r.matched} matched ·{" "}
                    {r.group_count} {r.group_count === 1 ? "group" : "groups"}
                  </>
                )}
              </div>
            )}
            <footer>
              <small>Data through {r.cutoff}</small>
              <button
                aria-label="Save query"
                aria-pressed={bookmarked}
                onClick={save}
              >
                <Icon name="bookmark" filled={bookmarked} />
              </button>
              <button
                aria-label="Share"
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
              (countData(r).total > 0 ? (
                <FullSelection
                  result={r}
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
              <section className="subpanel">
                <button onClick={edit}>Edit search</button>
                <button onClick={() => show("question")}>Edit question</button>
                <StyleChoices
                  card={card}
                  style={choose}
                  canCompare={canCompare}
                />
                {manage}
                {steps.length > 0 && (
                  <>
                    <h3>Search steps</h3>
                    {steps.map((s, i) => (
                      <button key={i} onClick={s.go}>
                        {s.title}
                      </button>
                    ))}
                  </>
                )}
                <h3>Current page</h3>
                <PageActions result={r} />
              </section>
            )}
          </article>
        </div>
        <div className="researchEvidence">
          {study && r.stages.length > 1 && (
            <div className="explore">
              <h3>{label}</h3>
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
                    {i + 1}. {readable(s.name)} · {s.groups}
                  </button>
                ))}
              </nav>
            </div>
          )}
          {study ? (
            <StudyAnswer
              result={r}
              onOpen={onOpen}
              onPage={onPage}
              tools={tools}
            />
          ) : r.matchup && r.drill == null ? (
            <>
              <Matchups result={r} apply={apply} onPage={onPage} />
              {tools()}
            </>
          ) : (
            <GameAnswer
              result={r}
              onOpen={onOpen}
              onPage={onPage}
              tools={tools}
            />
          )}
        </div>
      </div>
    </div>
  );
}
