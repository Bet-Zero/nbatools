import { Button } from "../design-system";
import styles from "./SampleQueries.module.css";

const EXAMPLES = [
  "Nikola Jokić’s last 10 games",
  "Celtics record in 2024–25",
  "Warriors playoff record in 2015–16",
];

export default function SampleQueries({
  onSelect,
}: {
  onSelect: (query: string) => void;
}) {
  return (
    <section
      className={styles.sampleQueries}
      aria-labelledby="example-questions"
    >
      <h2 id="example-questions" className={styles.panelTitle}>
        Start a draft
      </h2>
      <div className={styles.samples}>
        {EXAMPLES.map((query) => (
          <Button
            key={query}
            type="button"
            className={styles.sampleButton}
            onClick={() => onSelect(query)}
            size="sm"
            variant="secondary"
            fullWidth
          >
            <span className={styles.sampleQuery}>{query}</span>
          </Button>
        ))}
      </div>
    </section>
  );
}
