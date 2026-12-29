import { categoryIcon, icons } from "../../../../../packages/ui/category-icons";
import styles from "./CategoryIconPicker.module.css";

type Props = { slug: string; value: string; onChange: (key: string) => void };

export function CategoryIconPicker({ slug, value, onChange }: Props) {
  const current = categoryIcon(slug, value);
  const options = { "": { ...categoryIcon(slug), label: "Automatic" }, ...icons };

  return <details className={styles.picker}>
    <summary>
      <img width="48" height="48" alt="" src={current.src} />
      <span>Category icon<small>{value ? current.label : "Automatic"}</small></span>
      <strong>Choose icon</strong>
    </summary>
    <div className={styles.grid} role="group" aria-label="Category icon">
      {Object.entries(options).map(([key, option]) => (
        <button type="button" key={key} aria-pressed={key === value} onClick={() => onChange(key)}>
          <img width="40" height="40" alt="" src={option.src} />
          {option.label}
        </button>
      ))}
    </div>
  </details>;
}
