import { useEffect, useRef, useState } from "react";
import { fetchHealth } from "./api/client";
import AppShell from "./components/AppShell";
import EmptyState from "./components/EmptyState";
import FreshnessStatus from "./components/FreshnessStatus";
import QueryBar from "./components/QueryBar";
import SampleQueries from "./components/SampleQueries";
import SavedQueries from "./components/SavedQueries";
import SaveQueryDialog from "./components/SaveQueryDialog";
import { Badge } from "./design-system";
import useSavedQueries from "./hooks/useSavedQueries";
import styles from "./App.module.css";

export default function App() {
  const [online, setOnline] = useState<boolean | null>(null);
  const [draft, setDraft] = useState(
    () => new URLSearchParams(window.location.search).get("q") ?? "",
  );
  const [saving, setSaving] = useState(false);
  const saved = useSavedQueries();
  const input = useRef<HTMLInputElement>(null);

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
      status={online && <FreshnessStatus variant="banner" />}
      query={
        <QueryBar
          value={draft}
          onChange={setDraft}
          onSubmit={() => setSaving(true)}
          disabled={false}
          ref={input}
          label="Draft an NBA question"
          actionLabel="Save query"
        />
      }
      secondary={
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
      <div className={styles.stateStack}>
        <EmptyState />
        <SampleQueries onSelect={loadDraft} />
      </div>
    </AppShell>
  );
}
