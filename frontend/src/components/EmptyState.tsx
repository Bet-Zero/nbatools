import { Card } from "../design-system";
import styles from "./EmptyState.module.css";

export default function EmptyState() {
  return (
    <Card className={styles.emptyState} depth="card" padding="lg">
      <div className={styles.content}>
        <h2 className={styles.title}>Statistical search is unavailable</h2>
        <p className={styles.description}>
          You can draft and save questions in this browser while we rebuild
          search. Use Export to keep a copy of your saved questions.
        </p>
      </div>
    </Card>
  );
}
