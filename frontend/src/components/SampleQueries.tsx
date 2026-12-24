import { Button } from "../design-system";
import styles from "./SampleQueries.module.css";

export const EXAMPLES = [
  "Maxey PPG w/o Embiid in 2025–26",
  "Who averaged the most points in wins with at least five assists in 2025–26, minimum 10 such games?",
  "Which players averaged at least 25 points, 7 rebounds and 7 assists over 50 or more regular-season games in 2024–25? Include shooting percentages and turnovers.",
  "2025–26 Lakers games where LeBron James and Luka Dončić each scored at least 30",
  "Lakers record with and without Maxi Kleber in 2025-26",
  "2012–13 Miami longest winning streak",
  "Luka FG% in wins with 5+ assists in 2025–26",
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
