import "./components/guided/advanced.css";
import { Sheet, Segments } from "./components/explore/Controls";
import SearchBrand from "./components/SearchBrand";
import GuidedSearch from "./components/guided/GuidedSearch";
import { restore, type Choices } from "./components/guided/question";
import GuidedTransfer from "./components/GuidedTransfer";
import { useGuidedTransfer, withoutClause } from "./hooks/useGuidedTransfer";
import Icon from "./components/explore/Icon";
import { definitionText, isDefinition } from "./lib/definitionText";
import { Activity, Suspense, useEffect, useRef, useState } from "react";
import { fetchHealth } from "./api/client";
import type { Question, SavedQuery } from "./api/savedQueryTypes";
import { isStudy, type ResolvedRequest, type SearchResult } from "./api/study";
import type { SearchInput, SearchPage } from "./api/search";
import { newStudy } from "./components/study/examples";
import {
  PairEditor,
  SearchForm,
  StudyBuilder,
} from "./components/DeferredEditors";
import { singleSample } from "./components/explore/singleSample";
import { wordingFor } from "./components/explore/split";
import Preferences from "./components/explore/Preferences";
import { Settings, usePreferences } from "./hooks/preferences";
import AppShell from "./components/AppShell";
import { Coverage } from "./hooks/coverage";
import type { FreshnessResponse } from "./api/types";
import FreshnessStatus from "./components/FreshnessStatus";
import Loading from "./components/Loading";
import QueryHistory from "./components/QueryHistory";
import QueryBar from "./components/QueryBar";
import SampleQueries from "./components/SampleQueries";
import SavedQueries from "./components/SavedQueries";
import SaveQueryDialog from "./components/SaveQueryDialog";
import SearchFailure from "./components/SearchFailure";
import { changedStat, statLabel } from "./components/searchProgress";
import { Badge, Button } from "./design-system";
import useSavedQueries from "./hooks/useSavedQueries";
import useQueryHistory from "./hooks/useQueryHistory";
import { questionFor, questionKey, withScope } from "./storage/question";
import useSearch, { FollowUpAction } from "./hooks/useSearch";
import { perSubject, describeRequest, newRequest } from "./lib/search";
import styles from "./App.module.css";

type Editor = "game" | "study";
type Draft = { mode: Editor; revision: number; initial: ResolvedRequest };

export default function App() {
  const settings = usePreferences();
  const [coverage, report] = useState<FreshnessResponse | null>();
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
  const [statusTarget, setStatusTarget] = useState<HTMLDivElement | null>(null);
  const [notice, notify] = useState("");
  const [online, setOnline] = useState<boolean | null>(null);
  const [draft, setDraft] = useState(
    () => new URLSearchParams(window.location.search).get("q") ?? "",
  );
  const [saving, setSaving] = useState<Question | null>(null);
  const [loaded, setLoaded] = useState<SavedQuery | null>(null);
  const history = useQueryHistory();
  const [guided, guide] = useState(false);
  const [compactForm, setCompactForm] = useState<{
    initial?: Choices;
    revision: number;
  }>({ revision: 0 });
  const [pair, setPair] = useState(false);
  const [pairDraft, keepPair] = useState(false);
  function openPair() {
    transfer.reset();
    guide(false);
    keepPair(true);
    setPair(true);
  }
  const [builder, setBuilder] = useState(false);
  const [forms, setForms] = useState<Draft[]>([]);
  const comparing = forms[0]?.mode === "study";
  const saved = useSavedQueries();
  const input = useRef<HTMLTextAreaElement>(null);
  const {
    key,
    current: answer,
    views,
    split,
    focusIdentity,
    fieldNames,
    source,
    cancel,
    steps,
    busy,
    pending,
    paging,
    failure,
    region,
    controls,
    followUp,
    search,
    reset,
    retry,
    back,
  } = useSearch({
    pageSize: settings.prefs.size,
    report,
    record: settings.prefs.history ? history.addEntry : undefined,
    restore(input) {
      retain(undefined);
      transfer.reset();
      setLoaded(null);
      // Revisiting an answer is not an edit. Leave unfinished forms intact.
      setBuilder(false);
      setDraft("query" in input ? input.query : "");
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

  function openGuided(request?: ResolvedRequest) {
    const initial = request && !isStudy(request) ? restore(request) : undefined;
    if (request && !initial) return openForm(request);
    if (initial)
      setCompactForm((prev) => ({ initial, revision: prev.revision + 1 }));
    else if (compactForm.initial)
      setCompactForm((prev) => ({ revision: prev.revision + 1 }));
    setPair(false);
    setBuilder(true);
    guide(true);
  }
  function leaveGuided() {
    if (changing) {
      transfer.reset();
      retain(undefined);
      cancel();
      setBuilder(!!source && "request" in source);
    } else {
      setLoaded(null);
      loadDraft(draft);
    }
  }
  function openForm(target: Editor | ResolvedRequest) {
    guide(false);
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
    target: Editor | ResolvedRequest | "guided" = "guided",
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
    if (target === "guided") openGuided();
    else if (typeof target === "string") openForm(target);
    else openGuided(target);
    requestAnimationFrame(() => {
      controls.current
        ?.querySelector<HTMLElement>(".guideTop h2, select")
        ?.focus({ preventScroll: true });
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
      if (!run) return editSearch(item.request, true);
      // Rerunning a fixed definition doesn't need the editor's name lookup.
      transfer.reset();
      retain(undefined);
      preserve(undefined);
      reset();
      setBuilder(false);
      void search({ request: item.request }, "saved");
    } else {
      loadDraft(item.query);
      if (run) void search({ query: item.query });
    }
  }
  const compact =
    current && !("view" in current) && split?.answer.source === current
      ? current
      : null;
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
    current.rows.length &&
    (current.rows.every((row) => row.line) ||
      (singleSample(current) &&
        ["games", "count", "wins", "losses"].includes(
          current.request.calculation,
        ))) &&
    perSubject(current.request) &&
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
          focusIdentity,
        )
      : { query: draft };
  const wording =
    source && "query" in source
      ? source.query
      : current && !("view" in current)
        ? (question.caption ??
          describeRequest(current.request, current.identities))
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
    if (duplicate) {
      filter("");
      show("Saved");
      return;
    }
    if (
      saved.add({
        ...question,
        label: (question.caption || wording).slice(0, 70),
      })
    )
      notify("Bookmarked");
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
    if (!current || !views) return null;
    const { Research, Board, Inline, GameAnswer } = views;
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
      edit: (draft: ResolvedRequest = current.request) => editSearch(draft),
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
          prepared={split}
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
          focusIdentity={focusIdentity}
          fieldNames={fieldNames}
          presentation={source ?? research}
          wording={wording}
          {...navigation}
        />
      );
    if (!("view" in current))
      return <GameAnswer result={current} onBack={back} {...navigation} />;
    return null;
  }
  const atSearch =
    !builder &&
    !current &&
    !changing &&
    !failure &&
    !busy &&
    !isDefinition(draft);
  const landing = atSearch && !draft;
  return (
    <Settings.Provider value={settings}>
      <AppShell
        landing={landing}
        header={
          <div className={styles.headerContent}>
            <button className="brand" onClick={home}>
              <SearchBrand />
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
            {online === false && <Badge variant="danger">Search offline</Badge>}
          </div>
        }
        status={
          online && (
            <div hidden>
              <FreshnessStatus report={report} target={statusTarget} />
            </div>
          )
        }
        query={
          <div
            ref={controls}
            className={styles.controls}
            data-guided={(guided && builder && !current) || undefined}
            data-advanced={(!guided && builder && !current) || undefined}
          >
            {changing && !guided && (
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
            {atSearch && (
              <h1 className={styles.wordmark}>
                <SearchBrand />
              </h1>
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
                recent={
                  settings.prefs.history && settings.prefs.home !== "Recent"
                    ? history.history
                        .filter((q) => !q.request)
                        .map((q) => q.query)
                    : []
                }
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
            {!busy && !compact && !board && !research && (
              <div className={styles.actions} data-home={!current && !builder}>
                {!current && !builder && (
                  <button
                    className={styles.guide}
                    title="Guided search builder"
                    onClick={() => {
                      setLoaded(null);
                      editSearch();
                    }}
                  >
                    <Icon name="sliders" size={16} />
                    Guided search
                  </button>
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
            {guided && builder && !current && (
              <div className="guideTop guideWrap">
                <h2 tabIndex={-1}>Guided search</h2>
                <button type="button" onClick={leaveGuided}>
                  {changing ? "Back to answer" : "Back to typing"}
                  <Icon name="expand" size={14} />
                </button>
              </div>
            )}
            {builder && !current && !changing && draft.trim() && (
              <GuidedTransfer
                transfer={transfer}
                draft={draft}
                open={openGuided}
                revise={(text) => {
                  loadDraft(text);
                  if (text !== draft) preserve(draft);
                }}
              />
            )}
            {builder &&
              !guided &&
              !current &&
              !changing &&
              !pendingTransfer && (
                <nav className="advancedNav" aria-label="Advanced research">
                  <div>
                    <button
                      type="button"
                      onClick={() => {
                        transfer.reset();
                        setPair(false);
                        guide(true);
                      }}
                    >
                      <Icon name="back" size={15} /> Guided search
                    </button>
                    <button type="button" onClick={leaveGuided}>
                      Ask a question <Icon name="expand" size={14} />
                    </button>
                  </div>
                  <Segments
                    label="Research mode"
                    hideLabel
                    value={pair ? "pair" : comparing ? "study" : "game"}
                    choices={
                      [
                        ["game", "Game builder"],
                        ["pair", "Team matchups"],
                        ["study", "Compare & calculate"],
                      ] as const
                    }
                    onPick={(mode) => {
                      setLoaded(null);
                      if (mode === "pair") openPair();
                      else editSearch(mode);
                    }}
                  />
                </nav>
              )}
            <div inert={pendingTransfer || undefined} hidden={pendingTransfer}>
              {[undefined, compactForm.initial].map((initial, index) =>
                index === 1 && !initial ? null : (
                  <Activity
                    key={index}
                    mode={
                      builder &&
                      guided &&
                      !current &&
                      !!initial === !!compactForm.initial
                        ? "visible"
                        : "hidden"
                    }
                  >
                    <GuidedSearch
                      key={initial ? compactForm.revision : 0}
                      initial={initial}
                      onEdit={changing ? cancel : reset}
                      editing={changing}
                      busy={busy}
                      cancel={leaveGuided}
                      asText={useText}
                      run={runGuided}
                      advanced={(target) => {
                        if (target === "pair") openPair();
                        else openForm(target);
                      }}
                    />
                  </Activity>
                ),
              )}
              {pairDraft && (
                <Activity
                  mode={builder && !current && pair ? "visible" : "hidden"}
                >
                  <PairEditor onText={useText} busy={busy} run={runGuided} />
                </Activity>
              )}
              {forms.map(({ mode, initial, revision }, index) => (
                <Activity
                  key={mode + revision}
                  mode={
                    builder && !guided && !pair && !current && index === 0
                      ? "visible"
                      : "hidden"
                  }
                >
                  <Suspense fallback={<p role="status">Opening editor…</p>}>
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
                  </Suspense>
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
            {drawer === "Preferences" && (
              <Preferences
                close={() => show("")}
                recent={
                  history.history[0]?.caption || history.history[0]?.query
                }
                preview={
                  current &&
                  !("view" in current) &&
                  current.complete &&
                  current.drill == null
                    ? current
                    : undefined
                }
                status={online ? setStatusTarget : undefined}
              />
            )}
            {!drawer && saved.blocked && (
              <p role="alert">
                Saved changes are session-only. Export a backup from Saved
                before leaving.
              </p>
            )}
            {!drawer && !saving && saved.error && (
              <p role="alert">{saved.error}</p>
            )}
            {!drawer && history.storageError && (
              <p role="alert">
                Changes to Recent are session-only. Stored history could not be
                read or updated safely.
              </p>
            )}
            {["Saved", "Recent"].includes(drawer) && (
              <Sheet
                title="Your searches"
                className="librarySheet"
                action="Close"
                close={() => {
                  filter("");
                  show("");
                }}
              >
                <div className="libraryHead">
                  <Segments
                    label="Your searches"
                    hideLabel
                    choices={[
                      ["Saved", "Saved"],
                      ["Recent", "Recent"],
                    ]}
                    value={drawer}
                    onPick={(k) => {
                      filter("");
                      show(k);
                    }}
                  />
                  <label className="libraryFind">
                    <Icon name="search" size={17} />
                    <input
                      type="search"
                      aria-label={"Find in " + drawer}
                      value={find}
                      placeholder="Find a search"
                      onChange={(e) => filter(e.target.value)}
                    />
                  </label>
                </div>
                <div className="sheetBody">
                  {saved.blocked && (
                    <p role="alert">
                      Saved questions could not be stored safely. Changes are
                      session-only. Export a backup before leaving.
                    </p>
                  )}
                  {saved.error && !saving && <p role="alert">{saved.error}</p>}
                  {drawer === "Recent" && history.storageError && (
                    <p role="alert">
                      Changes to Recent are session-only. Stored history could
                      not be read or updated safely.
                    </p>
                  )}
                  {drawer === "Saved" ? (
                    <SavedQueries
                      error={saved.error}
                      queries={saved.queries.filter((q) =>
                        [q.label, q.caption, q.query, ...q.tags]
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
                  ) : (
                    <QueryHistory
                      entries={history.history.filter((q) =>
                        [q.caption, q.query]
                          .join(" ")
                          .toLowerCase()
                          .includes(find.toLowerCase()),
                      )}
                      onSelect={(item) => openQuestion(item, true)}
                      onEdit={(item) => openQuestion(item, false)}
                      total={history.history.length}
                      onClear={history.clearHistory}
                      onDelete={history.removeEntry}
                      saved={(item) =>
                        saved.queries.some(
                          (q) => questionKey(q) === questionKey(item),
                        )
                      }
                      onSave={(item) => {
                        const prior = saved.queries.find(
                          (q) => questionKey(q) === questionKey(item),
                        );
                        if (prior) {
                          filter(prior.label);
                          show("Saved");
                          return;
                        }
                        saved.add({
                          ...item,
                          label: (item.caption || item.query).slice(0, 70),
                        });
                      }}
                    />
                  )}
                </div>
                <div className="libraryFoot">
                  {removed && drawer === "Saved" && (
                    <button
                      className="undoRemoved"
                      onClick={() => {
                        if (saved.restore(removed)) remember(undefined);
                      }}
                    >
                      Undo removal of {removed.label}
                    </button>
                  )}
                  <small>
                    In this browser · Opening a search runs it again.
                  </small>
                </div>
              </Sheet>
            )}
            {!current &&
              !builder &&
              settings.prefs.home === "Recent" &&
              !failure &&
              !busy &&
              !draft && (
                <div data-home-recent="true">
                  <QueryHistory
                    home
                    entries={history.history}
                    onSelect={(item) => openQuestion(item, true)}
                    onEdit={(item) => openQuestion(item, false)}
                    onClear={history.clearHistory}
                  />
                </div>
              )}
          </>
        }
        dialog={
          saving && (
            <SaveQueryDialog
              editing={(updating && allowUpdate) || null}
              defaultQuery={saving.query}
              defaultRequest={saving.request}
              caption={saving.caption}
              error={saved.error}
              onSave={(value) => {
                if (
                  saved.add({
                    ...value,
                    caption:
                      value.query === saving.query ? saving.caption : undefined,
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
                    caption:
                      value.query === saving.query ? saving.caption : undefined,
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
          {pending && paging && (
            <div className={styles.paging}>
              <span role="status">Loading results…</span>
              <button type="button" onClick={cancel}>
                Cancel update
              </button>
            </div>
          )}
          {pending && !paging && (
            <Pending
              prior={current}
              page={pending}
              cancel={() => {
                cancel();
                if (!current && "query" in pending) input.current?.focus();
              }}
            />
          )}
          {failure && (
            <SearchFailure
              issue={failure}
              attemptedStat={
                current ? changedStat(failure.page, current.request) : undefined
              }
              onRetry={retry}
              onReturn={current ? cancel : undefined}
            >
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
            </SearchFailure>
          )}
          {current && failure && <Previous result={current} />}
          <Coverage.Provider value={coverage}>
            <FollowUpAction.Provider value={{ submit: followUp, busy, cancel }}>
              {answerView()}
            </FollowUpAction.Provider>
          </Coverage.Provider>
        </div>
      </AppShell>
    </Settings.Provider>
  );
}

function Pending({
  prior,
  page,
  cancel,
}: {
  prior?: SearchResult | null;
  page: SearchInput;
  cancel: () => void;
}) {
  const [show, reveal] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => reveal(true), 220);
    return () => clearTimeout(timer);
  }, []);
  return show ? (
    <>
      <Loading prior={prior} page={page} cancel={cancel} />
      {prior && <Previous result={prior} />}
    </>
  ) : null;
}

function Previous({ result }: { result: SearchResult }) {
  return (
    <p className={styles.previous}>
      <span>Previous answer</span>
      <strong>{statLabel(result.request)}</strong>
    </p>
  );
}
