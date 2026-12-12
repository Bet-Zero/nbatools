import { useEffect, useRef, useState } from "react";
import { fetchHealth } from "./api/client";
import AppShell from "./components/AppShell";
import ErrorBox from "./components/ErrorBox";
import FreshnessStatus from "./components/FreshnessStatus";
import Loading from "./components/Loading";
import QueryBar from "./components/QueryBar";
import GameAnswer from "./components/results/patterns/GameAnswer";
import SavedQueries from "./components/SavedQueries";
import SaveQueryDialog from "./components/SaveQueryDialog";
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
  const [initial, setInitial] = useState(newRequest);
  const saved = useSavedQueries();
  const input = useRef<HTMLInputElement>(null);
  const { current, busy, failure, region, search, reset, retry, back } =
    useSearch();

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
    setDraft(query);
    input.current?.focus();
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
        current ? (
          <Button
            onClick={() => {
              setInitial(current.request);
              reset();
            }}
          >
            Edit search
          </Button>
        ) : (
          <SearchForm
            busy={busy}
            initial={initial}
            onEdit={reset}
            onSearch={(request) => {
              setInitial(request);
              void search({ request });
            }}
          />
        )
      }
      secondary={
        <>
          <SavedQueries
            queries={saved.queries}
            onEdit={loadDraft}
            onSave={saved.add}
            onUpdate={saved.update}
            onDelete={saved.remove}
            onPin={saved.pin}
            onClearAll={saved.clearAll}
            onExport={saved.exportJSON}
            onImport={saved.importJSON}
          />
          <QueryBar
            value={draft}
            onChange={setDraft}
            onSubmit={() => setSaving(true)}
            disabled={false}
            ref={input}
            label="Draft an NBA question"
            actionLabel="Save query"
          />
        </>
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
        {busy && <Loading />}
        {failure && (
          <ErrorBox
            message={failure.message}
            onRetry={retry}
            retryLabel={
              failure.code === "generation_changed"
                ? "Run again with latest data"
                : "Retry"
            }
          />
        )}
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
