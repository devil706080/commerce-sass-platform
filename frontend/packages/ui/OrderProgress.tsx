import styles from "./OrderProgress.module.css";

const steps = [
  ["CONFIRMED", "Confirmed"],
  ["PACKED", "Packed"],
  ["OUT_FOR_DELIVERY", "Out for delivery"],
  ["DELIVERED", "Delivered"],
] as const;

type Props = {
  status: string;
  disabled?: boolean;
  onAdvance?: (status: string) => void;
};

export function OrderProgress({ status, disabled, onAdvance }: Props) {
  const current = steps.findIndex(([value]) => value === status);
  if (current === -1) return null;
  return <ol className={styles.track} aria-label="Delivery progress" aria-live="polite">
    {steps.map(([value, label], index) => {
      const done = index < current || status === "DELIVERED";
      const active = index === current;
      return <li key={value} className={styles.step} aria-current={active ? "step" : undefined}>
        {onAdvance && index === current + 1 ?
          <button type="button" className={styles.advance} disabled={disabled}
            onClick={() => onAdvance(value)} aria-label={"Mark " + label.toLowerCase()}>
            Mark {label.toLowerCase()}
          </button> :
          <span className={done ? styles.done : active ? styles.active : styles.future}>
            <span aria-hidden="true">{done ? "\u2713" : index + 1}</span>
            {label}
          </span>}
        {index < steps.length - 1 && <svg aria-hidden="true" viewBox="0 0 20 20" width="18" height="18"
          fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 10h14m-6-6 6 6-6 6"/>
        </svg>}
      </li>;
    })}
  </ol>;
}
