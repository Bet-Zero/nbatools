import { Activity, useEffect, useRef, useState } from "react";
import { fetchHealth } from "./api/client";
import type { Question, SavedQuery } from "./api/savedQueryTypes";
import { isStudy, type ResolvedRequest } from "./api/study";
import StudyBuilder from "./components/study/StudyBuilder";
import StudyAnswer from "./components/study/StudyAnswer";
import { newStudy } from "./components/study/examples";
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
import { questionFor } from "./storage/question";
import useSearch from "./hooks/useSearch";
import { newRequest } from "./lib/search";
import styles from "./App.module.css";

export default function App() {
  const [online, setOnline] = useState<boolean | null>(null);
  const [draft, setDraft] = useState(
    () => new URLSearchParams(window.location.search).get("q") ?? "",
  );
  const [saving, setSaving] = useState<Question | null>(null);
  const [loaded, setLoaded] = useState<SavedQuery | null>(null);
  const [formKey, setFormKey] = useState(0);
  const history = useQueryHistory();
  const [builder, setBuilder] = useState(false);
  const [initial, setInitial] = useState<ResolvedRequest>(newRequest);
  const saved = useSavedQueries();
  const input = useRef<HTMLTextAreaElement>(null);
  const {
    current,
    busy,
    failure,
    region,
    controls,
    search,
    reset,
    retry,
    back,
  } = useSearch({
    record: history.addEntry,
    restore(input) {
      setBuilder("request" in input);
      setLoaded(null);
      if ("request" in input) {
        setInitial(input.request);
        setFormKey((key) => key + 1);
      } else setDraft(input.query);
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

  function loadDraft(query: string) {
    reset();
    setBuilder(false);
    setDraft(query);
    requestAnimationFrame(() => input.current?.focus());
  }

  function editSearch(request?: ResolvedRequest) {
    reset();
    // Switching modes resumes an unfinished form, including unresolved names.
    // Editing a specific answer or saved search starts from its own scope.
    if (request) setInitial(request);
    if (request || !formKey) setFormKey((key) => key + 1);
    setBuilder(true);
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
    setLoaded(savedItem);
    if (item.request) {
      editSearch(item.request);
      if (run) void search({ request: item.request });
    } else {
      loadDraft(item.query);
      if (run) void search({ query: item.query });
    }
  }
  const question =
    current && (builder || isStudy(current.request) || current.request.analysis)
      ? questionFor({ request: current.request })
      : { query: draft };
  const allowUpdate =
    loaded &&
    Boolean(loaded.request) === !!question.request &&
    saved.queries.find((item) => item.id === loaded.id);

  return (
    <AppShell
      header={
        <div className={styles.headerContent}>
          <div className={styles.brandBlock}>
            <div className={styles.logoMark} aria-hidden="true">
              NT
            </div>
            <div>
              <h1 className={styles.appTitle}>nbatools</h1>
              <p className={styles.tagline}>NBA statistical search</p>
            </div>
          </div>
          {online === false && <Badge variant="danger">API offline</Badge>}
        </div>
      }
      status={online && <FreshnessStatus />}
      query={
        <div ref={controls} className={styles.controls}>
          {!builder && (
            <QueryBar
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
          <div className={styles.actions}>
            {builder && (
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
                size="sm"
                onClick={() => {
                  setLoaded(null);
                  editSearch();
                }}
              >
                Builder
              </Button>
            )}
            {!current && !builder && (
              <Button
                size="sm"
                onClick={() => {
                  setLoaded(null);
                  editSearch(newStudy());
                }}
              >
                Compare & calculate
              </Button>
            )}
            {builder && !current && (
              <Button
                size="sm"
                onClick={() => {
                  setLoaded(null);
                  editSearch(isStudy(initial) ? newRequest() : newStudy());
                }}
              >
                {isStudy(initial) ? "Game builder" : "Compare & calculate"}
              </Button>
            )}
            {current && (
              <Button size="sm" onClick={() => editSearch(current.request)}>
                Edit search
              </Button>
            )}
            {(!builder || current) && (
              <Button
                size="sm"
                disabled={!question.query.trim()}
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
                disabled={!question.query.trim()}
                onClick={() => setSaving(question)}
              >
                Update saved
              </Button>
            )}
          </div>
          {formKey > 0 && (
            <Activity mode={builder && !current ? "visible" : "hidden"}>
              {isStudy(initial) ? (
                <StudyBuilder
                  key={formKey}
                  initial={initial}
                  busy={busy}
                  onEdit={reset}
                  onSearch={(request) => {
                    setInitial(request);
                    void search({ request });
                  }}
                />
              ) : (
                <SearchForm
                  key={formKey}
                  busy={busy}
                  initial={initial}
                  onEdit={reset}
                  onSearch={(request) => {
                    setInitial(request);
                    void search({ request });
                  }}
                />
              )}
            </Activity>
          )}
        </div>
      }
      secondary={
        <>
          {saved.error && !saving && <p role="alert">{saved.error}</p>}
          <SavedQueries
            queries={saved.queries}
            onRun={(item) => openQuestion(item, true, item)}
            onEdit={(item) => openQuestion(item, false, item)}
            onSave={saved.add}
            onUpdate={saved.update}
            onDelete={saved.remove}
            onPin={saved.pin}
            onClearAll={saved.clearAll}
            onExport={saved.exportJSON}
            onImport={saved.importJSON}
          />
          {history.storageError && (
            <p role="alert">History could not be stored in this browser.</p>
          )}
          <QueryHistory
            entries={history.history}
            onSelect={(item) => openQuestion(item, true)}
            onEdit={(item) => openQuestion(item, false)}
            onClear={history.clearHistory}
            onDelete={history.removeEntry}
            onSave={(item) => {
              setLoaded(null);
              setSaving(item);
            }}
          />
        </>
      }
      dialog={
        saving && (
          <SaveQueryDialog
            editing={allowUpdate || null}
            defaultQuery={saving.query}
            defaultRequest={saving.request}
            error={saved.error}
            onSave={(value) => {
              if (saved.add(value)) setSaving(null);
            }}
            onUpdate={(id, value) => {
              if (saved.update(id, value)) setSaving(null);
            }}
            onCancel={() => setSaving(null)}
          />
        )
      }
    >
      <div className={styles.stateStack} ref={region} tabIndex={-1}>
        {!current && !builder && !busy && !failure && (
          <SampleQueries
            onSelect={(query) => {
              setLoaded(null);
              setDraft(query);
              void search({ query });
            }}
          />
        )}
        {busy && <Loading />}
        {failure && <SearchFailure issue={failure} onRetry={retry} />}
        {current &&
          !busy &&
          ("view" in current ? (
            <StudyAnswer
              result={current}
              onBack={back}
              onOpen={(page) => void search(page, "open")}
              onPage={(page) => void search(page, "page")}
            />
          ) : (
            <GameAnswer
              result={current}
              onBack={back}
              onOpen={(page) => void search(page, "open")}
              onPage={(page) => void search(page, "page")}
            />
          ))}
      </div>
    </AppShell>
  );
}
