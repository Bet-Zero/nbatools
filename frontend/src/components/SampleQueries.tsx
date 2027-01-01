import { useState } from "react";
import styles from "./SampleQueries.module.css";
import Icon from "./explore/Icon";
import { EXAMPLES, exampleGroups } from "./explore/examples";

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
      <div className={styles.shortcuts}>
        <button
          type="button"
          title={EXAMPLES[0]}
          onClick={() => onSelect(EXAMPLES[0])}
        >
          <Icon name="ball" size={15} />
          Maxey w/o Embiid
        </button>
        <button
          type="button"
          title={EXAMPLES[3]}
          onClick={() => onSelect(EXAMPLES[3])}
        >
          <Icon name="bars" size={15} />
          Scoring leaders
        </button>
      </div>
      <h2 id="example-questions">
        <button
          type="button"
          aria-expanded={more}
          onClick={() => expand(!more)}
        >
          {more ? "Hide sample questions" : "Explore sample questions"}
          <span aria-hidden="true" className={styles.count}>
            {EXAMPLES.length}
          </span>
          <Icon name={more ? "up" : "down"} size={15} />
        </button>
      </h2>
      {more &&
        exampleGroups.map(({ title, indices }) => (
          <div key={title} className={styles.group}>
            <h3>{title}</h3>
            {indices
              .map((index) => EXAMPLES[index])
              .map((query) => (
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
          </div>
        ))}
    </section>
  );
}
