import { Button } from "../design-system";
import styles from "./SampleQueries.module.css";

const EXAMPLES = [
  "Who averaged the most points in wins with at least five assists in 2025–26, minimum 10 such games?",
  "Show Luka Dončić’s points per game in 2025-26 wins with 5+ assists, home vs away",
  "How many times did Nikola Jokić score 30+ points in his last ten games in 2024?",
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
        Try a question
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
