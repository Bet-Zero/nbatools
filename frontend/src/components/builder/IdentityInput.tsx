import { useId } from "react";
import { normalize, identify } from "./inputs";
import type { Identity } from "../../api/search";
import styles from "../SearchForm.module.css";

interface Props {
  label: string;
  names?: Identity[];
  text: string;
  setText: (value: string) => void;
  single?: boolean;
  placeholder?: string;
}

export default function IdentityInput({
  label,
  names = [],
  text,
  setText,
  single,
  placeholder,
}: Props) {
  const id = useId();
  const last = text.lastIndexOf(",") + 1;
  const term = normalize(text.slice(last));
  const selected = identify(text, names)
    ?.map((value) => names.find((row) => row.id === value)?.name)
    .filter(Boolean);
  const choices = names
    .filter(
      (item) =>
        normalize(item.name).includes(term) ||
        item.abbr?.toLowerCase().startsWith(term) ||
        String(item.id).startsWith(term),
    )
    .slice(0, 40);
  return (
    <div className={styles.identity}>
      <label htmlFor={id}>
        {label}
        <input
          id={id}
          value={text}
          placeholder={placeholder ?? "Name or ID"}
          list={id + "-choices"}
          required={single}
          autoComplete="off"
          maxLength={single ? 120 : 2000}
          onChange={(e) => setText(e.target.value)}
          aria-describedby={id + "-selected"}
        />
      </label>
      <datalist id={id + "-choices"}>
        {choices.map((person) => (
          <option
            key={person.id}
            value={text.slice(0, last) + (last ? " " : "") + person.id}
            label={person.name + (person.abbr ? " · " + person.abbr : "")}
          />
        ))}
      </datalist>
      <small id={id + "-selected"}>{selected?.join(", ")}</small>
    </div>
  );
}
