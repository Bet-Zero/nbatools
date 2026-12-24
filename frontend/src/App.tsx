import GuidedTransfer from "./components/GuidedTransfer";
import { useGuidedTransfer, withoutClause } from "./hooks/useGuidedTransfer";
import Research from "./components/explore/Research";
import Icon from "./components/explore/Icon";
import { definitionText, isDefinition } from "./lib/definitionText";
import { Activity, useEffect, useRef, useState } from "react";
import { fetchHealth } from "./api/client";
import type { Question, SavedQuery } from "./api/savedQueryTypes";
import { isStudy, type ResolvedRequest } from "./api/study";
import StudyBuilder from "./components/study/StudyBuilder";
import type { SearchPage } from "./api/search";
import { newStudy } from "./components/study/examples";
import { PairEditor } from "./components/explore/PairEditor";
import Board from "./components/explore/Board";
import Inline from "./components/explore/Inline";
import { inline, wordingFor } from "./components/explore/split";
import Preferences from "./components/explore/Preferences";
import { Settings, usePreferences } from "./hooks/preferences";
import AppShell from "./components/AppShell";
import FreshnessStatus from "./components/FreshnessStatus";
import Loading from "./components/Loading";
import QueryHistory from "./components/QueryHistory";
import QueryBar from "./components/QueryBar";
import GameAnswer from "./components/results/patterns/GameAnswer";
import SampleQueries from "./components/SampleQueries";
import SavedQueries from "./components/SavedQueries";
import SaveQueryDialog from "./components/SaveQueryDialog";
import SearchFailure from "./components/SearchFailure";
import SearchForm from "./components/SearchForm";
import { Badge, Button } from "./design-system";
import useSavedQueries from "./hooks/useSavedQueries";
import useQueryHistory from "./hooks/useQueryHistory";
import { questionFor, questionKey, withScope } from "./storage/question";
import useSearch from "./hooks/useSearch";
import { describeRequest, newRequest } from "./lib/search";
import styles from "./App.module.css";

type Editor = "game" | "study";
type Draft = { mode: Editor; revision: number; initial: ResolvedRequest };

export default function App() {
  const settings = usePreferences();
  const [find, filter] = useState("");
  const [reopened, reopen] = useState<Question | null>(null);
  const [removed, remember] = useState<SavedQuery>();
  const transfer = useGuidedTransfer();
  function revised(clause?: string) {
    return withoutClause(draft, clause);
  }
  const [editing, retain] = useState<string>();
  const [original, preserve] = useState<string>();
  const [drawer, show] = useState("");
  const [notice, notify] = useState("");
  const [online, setOnline] = useState<boolean | null>(null);
  const [draft, setDraft] = useState(
    () => new URLSearchParams(window.location.search).get("q") ?? "",
  );
  const [saving, setSaving] = useState<Question | null>(null);
  const [loaded, setLoaded] = useState<SavedQuery | null>(null);
  const history = useQueryHistory();
  const [pair, setPair] = useState(false);
  const [builder, setBuilder] = useState(false);
  const [forms, setForms] = useState<Draft[]>([]);
  const comparing = forms[0]?.mode === "study";
  const saved = useSavedQueries();
  const input = useRef<HTMLTextAreaElement>(null);
  const {
    key,
    current: answer,
    source,
    cancel,
    steps,
    busy,
    failure,
    region,
    controls,
    search,
    reset,
    retry,
    back,
  } = useSearch({
    pageSize: settings.prefs.size,
    record: settings.prefs.history ? history.addEntry : undefined,
    restore(input) {
      retain(undefined);
      transfer.reset();
      setLoaded(null);
      if ("request" in input) openForm(input.request);
      else {
        setBuilder(false);
        setDraft(input.query);
      }
    },
  });

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((health) => {
        if (active) setOnline(health.status === "ok");
      })
      .catch(() => {
        if (active) setOnline(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const changing = !!editing && editing === key && !!answer;
  const current = changing ? undefined : answer;
  function useText(request: ResolvedRequest) {
    if (!isDefinition(draft)) preserve(draft);
    loadDraft(definitionText(request));
  }
  const pendingTransfer = transfer.pending;
  function runGuided(request: ResolvedRequest) {
    if (pendingTransfer) return;
    if (changing)
      void search({ request, generation: answer.generation }, "edit");
    else void search({ request });
  }
  function loadDraft(query: string) {
    retain(undefined);
    if (!isDefinition(query)) preserve(undefined);
    transfer.reset();
    reset();
    setBuilder(false);
    setDraft(query);
    requestAnimationFrame(() => input.current?.focus());
  }

  function openForm(target: Editor | ResolvedRequest) {
    const mode =
      typeof target === "string" ? target : isStudy(target) ? "study" : "game";
    // Keep the visible form first for keyboard focus. Only an explicit request
    // replaces a draft, including unresolved names and incomplete calculations.
    setForms((previous) => {
      const draft = previous.find((form) => form.mode === mode);
      const other = previous.filter((form) => form.mode !== mode);
      if (draft && typeof target === "string") return [draft, ...other];
      const initial =
        typeof target !== "string"
          ? target
          : mode === "study"
            ? newStudy()
            : newRequest();
      return [
        { mode, initial, revision: (draft?.revision ?? 0) + 1 },
        ...other,
      ];
    });
    setPair(false);
    setBuilder(true);
  }

  function editSearch(
    target: Editor | ResolvedRequest = "game",
    independent = false,
  ) {
    transfer.reset();
    if (!independent && answer) {
      cancel();
      retain(key);
    } else {
      reset();
      retain(undefined);
    }
    openForm(target);
    requestAnimationFrame(() => {
      controls.current?.querySelector("select")?.focus({ preventScroll: true });
      controls.current?.scrollIntoView?.({ block: "start" });
    });
  }

  function openQuestion(
    item: Question,
    run: boolean,
    savedItem: SavedQuery | null = null,
  ) {
    show("");
    setLoaded(savedItem);
    reopen(item);
    notify("");
    if (item.request) {
      setDraft("");
      editSearch(item.request, true);
      if (run) void search({ request: item.request });
    } else {
      loadDraft(item.query);
      if (run) void search({ query: item.query });
    }
  }
  const compact =
    current && !("view" in current) && inline(current) ? current : null;
  const initialSize =
    source && "request" in source ? source.page_size : undefined;
  const board =
    current &&
    !("view" in current) &&
    !compact &&
    !current.offset &&
    current.drill == null &&
    current.complete &&
    !current.request.split_by_player &&
    !current.request.end_season &&
    current.rows.length &&
    current.rows.every((row) => row.line) &&
    current.request.group_by === (current.request.subject ?? "player") &&
    !current.request.analysis?.within.length
      ? current
      : null;
  const research =
    current &&
    !compact &&
    !board &&
    ("view" in current || current.complete != null)
      ? current
      : null;
  const matrix =
    current &&
    !("view" in current) &&
    current.request.matchup?.kind === "matrix";
  const question: Question =
    current && source
      ? withScope(
          questionFor(
            matrix &&
              "query" in source &&
              /\b(?:19|20)\d\d\b/.test(source.query)
              ? { request: current.request }
              : source,
          ),
          current,
        )
      : { query: draft };
  const wording =
    source && "query" in source
      ? source.query
      : current && !("view" in current)
        ? describeRequest(current.request, current.identities)
        : question.query;
  const moved =
    reopened &&
    questionKey(reopened) === questionKey(question) &&
    reopened.lastScope &&
    question.lastScope &&
    reopened.lastScope !== question.lastScope;
  const [updating, setUpdating] = useState(false);
  function home() {
    reopen(null);
    preserve(undefined);
    retain(undefined);
    transfer.reset();
    reset();
    show("");
    setLoaded(null);
    setBuilder(false);
    setDraft("");
    notify("");
  }
  const questionId = current && questionKey(question);
  const duplicate =
    !!current && saved.queries.some((item) => questionKey(item) === questionId);
  function bookmark() {
    if (duplicate || saved.add({ ...question, label: wording.slice(0, 70) }))
      notify(duplicate ? "Already saved" : "Bookmarked");
  }
  const allowUpdate =
    loaded &&
    (!loaded.request || question.request) &&
    saved.queries.find((item) => item.id === loaded.id);

  const manage = (
    <>
      <h3>Saved work</h3>
      <button onClick={() => setSaving(question)}>Save a copy</button>
      {allowUpdate && (
        <button
          onClick={() => {
            setUpdating(true);
            setSaving(question);
          }}
        >
          Update saved
        </button>
      )}
    </>
  );
  function answerView() {
    if (!current) return null;
    const navigation = {
      onOpen: (page: SearchPage) => void search(page, "open"),
      onPage: (page: SearchPage) => void search(page, "page"),
    };
    const english = source && "query" in source ? source.query : undefined;
    const shared = {
      manage,
      steps,
      back,
      bookmarked: duplicate,
      save: bookmark,
      english,
      edit: () => editSearch(current.request),
      ask: (query: string) => {
        transfer.reset();
        setBuilder(false);
        setLoaded(null);
        reopen(null);
        setDraft(query);
        notify("");
        void search({ query });
      },
      apply: (request: ResolvedRequest) => {
        notify("");
        void search({ request, generation: current.generation }, "edit");
      },
      refresh: () => void search({ request: current.request }),
    };
    if (compact)
      return (
        <Inline
          key={key}
          {...shared}
          result={compact}
          wording={english ?? wordingFor(compact)}
        />
      );
    if (board)
      return (
        <Board
          key={key}
          {...shared}
          result={board}
          initialSize={initialSize}
          wording={wording}
        />
      );
    if (research)
      return (
        <Research
          key={key}
          {...shared}
          result={research}
          presentation={source ?? research}
          wording={wording}
          {...navigation}
        />
      );
    if (!("view" in current))
      return <GameAnswer result={current} onBack={back} {...navigation} />;
    return null;
  }
  return (
    <Settings.Provider value={settings}>
      <AppShell
        header={
          <div className={styles.headerContent}>
            <button className="brand" onClick={home}>
              <svg
                viewBox="0 0 32 32"
                width="25"
                height="25"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
              >
                <circle cx="13" cy="13" r="10" />
                <path d="M20 20l10 10M4 8l18 10M8 22l10-18M4 16Q12 15 11 3M15 23Q15 13 23 12" />
              </svg>{" "}
              NBA Tools
            </button>
            <nav className="toplinks">
              {["Recent", "Saved", "Preferences"].map((k, i) => (
                <button
                  key={k}
                  aria-label={k}
                  aria-expanded={drawer === k}
                  onClick={() => (filter(""), show(drawer === k ? "" : k))}
                >
                  {i === 2 ? <Icon name="preferences" /> : k}
                </button>
              ))}
            </nav>
            {online === false && <Badge variant="danger">API offline</Badge>}
          </div>
        }
        status={
          online && (
            <div hidden={drawer !== "Preferences"}>
              <FreshnessStatus />
            </div>
          )
        }
        query={
          <div ref={controls} className={styles.controls}>
            {changing && (
              <div className="handoff">
                <b>Editing a copy</b>{" "}
                <button
                  onClick={() => {
                    transfer.reset();
                    retain(undefined);
                    cancel();
                    setBuilder(!!source && "request" in source);
                  }}
                >
                  Cancel and return to previous answer
                </button>
              </div>
            )}
            {original != null && !builder && !current && (
              <button className="notice" onClick={() => loadDraft(original)}>
                Restore original question
              </button>
            )}
            {!builder && !compact && !board && !research && (
              <QueryBar
                ambiguity={
                  failure?.problem?.resolve_as
                    ? {
                        mention: failure.problem.clause,
                        useId: failure.problem.resolve_as === "player_id",
                      }
                    : undefined
                }
                recent={settings.prefs.history && settings.prefs.home !== "Recent"
                  ? history.history.filter((q) => !q.request).map((q) => q.query)
                  : []}
                suggestOnFocus={settings.prefs.home !== "Nothing"}
                value={draft}
                onChange={(value) => {
                  reset();
                  setDraft(value);
                }}
                onSubmit={(query) => void search({ query })}
                disabled={false}
                busy={busy}
                ref={input}
                actionLabel="Search"
              />
            )}
            {!compact && !board && !research && (
              <div className={styles.actions} data-home={!current && !builder}>
                {builder && !changing && (
                  <Button
                    size="sm"
                    onClick={() => {
                      setLoaded(null);
                      loadDraft(draft);
                    }}
                  >
                    Ask a question
                  </Button>
                )}
                {!current && !builder && (
                  <Button
                    title="Guided search builder"
                    size="sm"
                    onClick={() => {
                      setLoaded(null);
                      editSearch();
                    }}
                  >
                    Guided search
                  </Button>
                )}
                {!current && !builder && (
                  <Button
                    size="sm"
                    onClick={() => {
                      setLoaded(null);
                      editSearch("study");
                    }}
                  >
                    Compare & calculate
                  </Button>
                )}
                {builder && !current && !changing && (
                  <Button
                    size="sm"
                    onClick={() => {
                      setLoaded(null);
                      editSearch(comparing ? "game" : "study");
                    }}
                  >
                    {comparing ? "Game builder" : "Compare & calculate"}
                  </Button>
                )}
                {current && (
                  <Button size="sm" onClick={() => editSearch(current.request)}>
                    Edit search
                  </Button>
                )}
                {(!builder || current) && question.query.trim() && (
                  <Button
                    size="sm"
                    disabled={busy || !question.query.trim()}
                    onClick={() => {
                      setLoaded(null);
                      setSaving(question);
                    }}
                  >
                    Save query
                  </Button>
                )}
                {allowUpdate && (!builder || current) && (
                  <Button
                    size="sm"
                    disabled={busy || !question.query.trim()}
                    onClick={() => {
                      setUpdating(true);
                      setSaving(question);
                    }}
                  >
                    Update saved
                  </Button>
                )}
              </div>
            )}
            {builder &&
              !current &&
              !comparing &&
              !pair &&
              !changing &&
              !pendingTransfer && (
                <div className="explore starters">
                  {["Player", "Team", "Leaders"].map((name, i) => (
                    <button
                      key={name}
                      onClick={() => {
                        const subject = i === 1 ? "team" : "player";
                        transfer.reset();
                        openForm({
                          ...newRequest(),
                          subject,
                          group_by: subject,
                          rank: i === 2 ? "desc" : null,
                        });
                      }}
                    >
                      {name}
                    </button>
                  ))}
                </div>
              )}
            {builder && !current && !changing && draft.trim() && (
              <GuidedTransfer
                transfer={transfer}
                draft={draft}
                open={openForm}
                revise={(text) => {
                  loadDraft(text);
                  if (text !== draft) preserve(draft);
                }}
              />
            )}
            {builder && !current && !changing && !pendingTransfer && (
              <Button
                size="sm"
                onClick={() => {
                  transfer.reset();
                  setPair(!pair);
                }}
              >
                {pair ? "Return to builder" : "Team matchups"}
              </Button>
            )}
            <div inert={pendingTransfer || undefined} hidden={pendingTransfer}>
              {builder && !current && pair && (
                <PairEditor onText={useText} busy={busy} run={runGuided} />
              )}
              {forms.map(({ mode, initial, revision }, index) => (
                <Activity
                  key={mode + revision}
                  mode={
                    builder && !pair && !current && index === 0
                      ? "visible"
                      : "hidden"
                  }
                >
                  {!isStudy(initial) && initial.matchup ? (
                    <PairEditor
                      onText={useText}
                      initial={initial}
                      busy={busy}
                      run={runGuided}
                    />
                  ) : isStudy(initial) ? (
                    <StudyBuilder
                      initial={initial}
                      busy={busy}
                      onEdit={changing ? cancel : reset}
                      onText={useText}
                      onSearch={runGuided}
                    />
                  ) : (
                    <SearchForm
                      busy={busy}
                      initial={initial}
                      onEdit={changing ? cancel : reset}
                      onText={useText}
                      onSearch={runGuided}
                    />
                  )}
                </Activity>
              ))}
            </div>
          </div>
        }
        secondary={
          <>
            {settings.blocked && (
              <p role="alert">
                Preferences are available for this session only.
              </p>
            )}
            {drawer === "Preferences" && <Preferences />}
            {["Saved", "Recent"].includes(drawer) && (
              <div className="explore">
                <input
                  aria-label={"Find in " + drawer}
                  placeholder={"Find in " + drawer}
                  value={find}
                  onChange={(e) => filter(e.target.value)}
                />
                <button
                  onClick={() => {
                    filter("");
                    show("");
                  }}
                >
                  Close
                </button>
              </div>
            )}
            {removed && (
              <button
                className="notice"
                onClick={() => {
                  if (saved.restore(removed)) remember(undefined);
                }}
              >
                Undo removal of {removed.label}
              </button>
            )}
            {saved.blocked && (
              <p role="alert">
                Saved questions could not be stored safely. Changes are
                session-only. Export a backup before leaving.
              </p>
            )}
            {saved.error && !saving && <p role="alert">{saved.error}</p>}
            <div hidden={drawer !== "Saved"}>
              <SavedQueries
                queries={saved.queries.filter((q) =>
                  [q.label, q.query, ...q.tags]
                    .join(" ")
                    .toLowerCase()
                    .includes(find.toLowerCase()),
                )}
                onRun={(item) => openQuestion(item, true, item)}
                onEdit={(item) => openQuestion(item, false, item)}
                onSave={saved.add}
                onUpdate={saved.update}
                onDelete={(id) => {
                  if (saved.remove(id))
                    remember(saved.queries.find((q) => q.id === id));
                }}
                onPin={saved.pin}
                total={saved.queries.length}
                onClearAll={() => {
                  if (saved.clearAll()) remember(undefined);
                }}
                onExport={saved.exportJSON}
                onImport={saved.importJSON}
              />
            </div>
            {history.storageError && (
              <p role="alert">
                Changes to Recent are session-only. Stored history could not be
                read or updated safely.
              </p>
            )}
            <div
              data-home-recent={!drawer && !current && !builder && settings.prefs.home === "Recent"}
              hidden={
                drawer !== "Recent" &&
                !!(
                  drawer ||
                  current ||
                  builder ||
                  settings.prefs.home !== "Recent"
                )
              }
            >
              {!history.history.length && "No recent searches."}
              <QueryHistory
                entries={history.history.filter((q) =>
                  q.query.toLowerCase().includes(find.toLowerCase()),
                )}
                onSelect={(item) => openQuestion(item, true)}
                onEdit={(item) => openQuestion(item, false)}
                total={history.history.length}
                onClear={history.clearHistory}
                onDelete={history.removeEntry}
                onSave={(item) => {
                  setLoaded(null);
                  setSaving(item);
                }}
              />
            </div>
          </>
        }
        dialog={
          saving && (
            <SaveQueryDialog
              editing={(updating && allowUpdate) || null}
              defaultQuery={saving.query}
              defaultRequest={saving.request}
              error={saved.error}
              onSave={(value) => {
                if (
                  saved.add({
                    ...value,
                    lastScope:
                      value.query === saving.query
                        ? saving.lastScope
                        : undefined,
                  })
                ) {
                  setUpdating(false);
                  setSaving(null);
                  show("Saved");
                }
              }}
              onUpdate={(id, value) => {
                if (
                  saved.update(id, {
                    ...value,
                    lastScope:
                      value.query === saving.query
                        ? saving.lastScope
                        : undefined,
                  })
                ) {
                  setUpdating(false);
                  setSaving(null);
                  notify("Saved question updated");
                }
              }}
              onCancel={() => {
                setUpdating(false);
                setSaving(null);
              }}
            />
          )
        }
      >
        <div className={styles.stateStack} ref={region} tabIndex={-1}>
          {!current &&
            !builder &&
            !busy &&
            !failure &&
            settings.prefs.home === "Examples" && (
              <SampleQueries
                onFill={loadDraft}
                onSelect={(query) => {
                  setLoaded(null);
                  setDraft(query);
                  void search({ query });
                }}
              />
            )}
          {moved && (
            <p role="status">
              Last run · {reopened.lastScope}. Now · {question.lastScope}.
            </p>
          )}
          {notice && (
            <button className="notice" role="status" onClick={() => notify("")}>
              {notice}
              {saved.blocked &&
                (notice === "Bookmarked" ||
                  notice === "Saved question updated") &&
                " for this session only. Export a backup from Saved."}{" "}
              ×
            </button>
          )}
          {busy && <Pending prior={!!current} cancel={cancel} />}
          {current && (busy || failure) && <strong>Previous answer</strong>}
          {failure && <SearchFailure issue={failure} onRetry={retry} />}
          {!current &&
            !builder &&
            failure?.problem?.kind === "wording" &&
            revised(failure.problem.clause) && (
              <button
                className="notice"
                onClick={() => {
                  const next = revised(failure.problem?.clause)!;
                  loadDraft(next);
                  preserve(draft);
                }}
              >
                Remove “{failure.problem.clause}” and review
              </button>
            )}
          {current && failure && (
            <button className="notice" onClick={cancel}>
              Return to previous answer
            </button>
          )}
          {answerView()}
        </div>
      </AppShell>
    </Settings.Provider>
  );
}

function Pending({ prior, cancel }: { prior: boolean; cancel: () => void }) {
  const [show, reveal] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => reveal(true), 220);
    return () => clearTimeout(timer);
  }, []);
  return show ? (
    <div className="pending">
      {prior ? <span role="status">Updating answer…</span> : <Loading />}
      <Button onClick={cancel}>Cancel</Button>
    </div>
  ) : null;
}
