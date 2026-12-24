import { useState } from "react";
import styles from "./SampleQueries.module.css";
import Icon from "./explore/Icon";
import { EXAMPLES } from "./explore/examples";

export default function SampleQueries({
  onSelect,
  onFill,
}: {
  onSelect: (query: string) => void;
  onFill: (query: string) => void;
}) {
  const [more, expand] = useState(false);
  return (
    <section
      className={styles.sampleQueries}
      aria-labelledby="example-questions"
    >
      <h2 id="example-questions">Try a question</h2>
      {EXAMPLES.slice(0, more ? EXAMPLES.length : 4).map((query) => (
        <div className={styles.sample} key={query}>
          <button type="button" onClick={() => onSelect(query)}>
            <Icon name="search" size={16} />
            {query}
          </button>
          <button
            type="button"
            title="Fill to edit"
            aria-label={"Edit example " + query}
            onClick={() => onFill(query)}
          >
            <Icon name="fill" size={18} />
          </button>
        </div>
      ))}
      <button type="button" aria-expanded={more} onClick={() => expand(!more)}>
        {more ? "Fewer examples" : "More examples"}{" "}
        <Icon name={more ? "up" : "down"} size={16} />
      </button>
    </section>
  );
}
