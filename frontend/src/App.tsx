import { useEffect, useRef, useState } from "react";
import { fetchHealth } from "./api/client";
import type { GameRequest } from "./api/search";
import AppShell from "./components/AppShell";
import FreshnessStatus from "./components/FreshnessStatus";
import Loading from "./components/Loading";
import QueryBar from "./components/QueryBar";
import GameAnswer from "./components/results/patterns/GameAnswer";
import SampleQueries from "./components/SampleQueries";
import SavedQueries from "./components/SavedQueries";
import SaveQueryDialog from "./components/SaveQueryDialog";
import SearchFailure from "./components/SearchFailure";
import SearchForm from "./components/SearchForm";
import { Badge, Button } from "./design-system";
import useSavedQueries from "./hooks/useSavedQueries";
import useSearch from "./hooks/useSearch";
import { newRequest } from "./lib/search";
import styles from "./App.module.css";

export default function App() {
  const [online, setOnline] = useState<boolean | null>(null);
  const [draft, setDraft] = useState(
    () => new URLSearchParams(window.location.search).get("q") ?? "",
  );
  const [saving, setSaving] = useState(false);
  const [builder, setBuilder] = useState(false);
  const [initial, setInitial] = useState(newRequest);
  const saved = useSavedQueries();
  const input = useRef<HTMLTextAreaElement>(null);
  const controls = useRef<HTMLDivElement>(null);
  const { current, busy, failure, region, search, reset, retry, back } =
    useSearch({
      restore(input) {
        setBuilder("request" in input);
        if ("request" in input) setInitial(input.request);
        else setDraft(input.query);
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

  function editSearch(request: GameRequest) {
    reset();
    setInitial(request);
    setBuilder(true);
    requestAnimationFrame(() => {
      controls.current?.querySelector("select")?.focus({ preventScroll: true });
      controls.current?.scrollIntoView?.({ block: "start" });
    });
  }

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
              <Button size="sm" onClick={() => loadDraft(draft)}>
                Ask a question
              </Button>
            )}
            {!current && !builder && (
              <Button size="sm" onClick={() => editSearch(initial)}>
                Builder
              </Button>
            )}
            {current && (
              <Button size="sm" onClick={() => editSearch(current.request)}>
                Edit search
              </Button>
            )}
            {!builder && (
              <Button
                size="sm"
                disabled={!draft.trim()}
                onClick={() => setSaving(true)}
              >
                Save query
              </Button>
            )}
          </div>
          {builder && !current && (
            <SearchForm
              busy={busy}
              initial={initial}
              onEdit={reset}
              onSearch={(request) => {
                setInitial(request);
                void search({ request });
              }}
            />
          )}
        </div>
      }
      secondary={
        <SavedQueries
          queries={saved.queries}
          onRun={(query) => {
            loadDraft(query);
            void search({ query });
          }}
          onEdit={loadDraft}
          onSave={saved.add}
          onUpdate={saved.update}
          onDelete={saved.remove}
          onPin={saved.pin}
          onClearAll={saved.clearAll}
          onExport={saved.exportJSON}
          onImport={saved.importJSON}
        />
      }
      dialog={
        saving && (
          <SaveQueryDialog
            defaultQuery={draft}
            onSave={(value) => {
              saved.add(value);
              setSaving(false);
            }}
            onCancel={() => setSaving(false)}
          />
        )
      }
    >
      <div className={styles.stateStack} ref={region} tabIndex={-1}>
        {!current && !builder && !busy && !failure && (
          <SampleQueries
            onSelect={(query) => {
              setDraft(query);
              void search({ query });
            }}
          />
        )}
        {busy && <Loading />}
        {failure && <SearchFailure issue={failure} onRetry={retry} />}
        {current && !busy && (
          <GameAnswer
            result={current}
            onBack={back}
            onOpen={(page) => void search(page, "open")}
            onPage={(page) => void search(page, "page")}
          />
        )}
      </div>
    </AppShell>
  );
}
