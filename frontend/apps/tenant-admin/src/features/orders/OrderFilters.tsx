import styles from "./orders.module.css";

type Props = {
  statuses: Record<string,string>;
  disabled: boolean;
  onError: (message: string) => void;
  onApply: (query: string) => void;
  refunds?: boolean;
};

export function OrderFilters({ statuses, disabled, onError, onApply, refunds }: Props) {
  return (
    <form className={styles.filters} onSubmit={event => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      const params = new URLSearchParams();
      const from = String(data.get("from"));
      const to = String(data.get("to"));
      if (from && to && from > to) { onError("Choose an end date on or after the start date."); return; }
      if (from) params.set("start", new Date(from+"T00:00:00").toISOString());
      if (to) {
        const end = new Date(to+"T00:00:00");
        end.setDate(end.getDate()+1);
        params.set("end", end.toISOString());
      }
      if (data.get("status")) params.set(refunds ? "stage" : "status", String(data.get("status")));
      onApply(params.toString());
    }} onReset={() => onApply("")}>
      <label>From<input type="date" name="from"/></label>
      <label>Through<input type="date" name="to"/></label>
      <label>{refunds ? "Refund" : "Order"} status<select name="status"><option value="">All statuses</option>
        {Object.entries(statuses).map(([key,value]) => <option key={key} value={key}>{value}</option>)}
      </select></label>
      <button disabled={disabled} className={styles.apply}>Apply filters</button>
      <button disabled={disabled} type="reset">Clear</button>
    </form>
  );
}
