import { useEffect, useState } from "react";
import { getAccessToken } from "@/lib/keycloak";
import styles from "./queue.module.css";

type Item = { id: string; submitted_at: string };
type Batch = { sample?: boolean; items: Item[]; has_more: boolean };

export async function reviewRequest(path = "", method = "GET") {
  return fetch("/api/tenant/media/api/v1/admin/prescriptions" + path, {
    method, cache: "no-store", headers: { Authorization: `Bearer ${await getAccessToken()}` },
  });
}

function Review({ item, refresh, sample }: { item: Item; sample?: boolean; refresh: () => void }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    if (sample) return;
    let src = "";
    reviewRequest("/" + item.id + "/content").then(async response => {
      if (!response.ok || response.headers.get("content-type") !== "image/webp") throw Error();
      const blob = await response.blob();
      if (active) { src = URL.createObjectURL(blob); setUrl(src); }
    }).catch(() => setError("Preview unavailable. Refresh the queue."));
    return () => { active = false; if (src) URL.revokeObjectURL(src); };
  }, [item.id, sample]);

  async function decide(decision: "APPROVED" | "REJECTED") {
    if (!window.confirm(decision === "APPROVED" ? "Approve this submission?" : "Reject this submission?")) return;
    setBusy(true);
    try {
      const response = await reviewRequest("/" + item.id + "/" + decision, "PUT");
      if (!response.ok) throw Error();
      refresh();
    } catch {
      setError("Decision could not be confirmed. Refresh the queue.");
    }
  }

  return <div>
    {error ? <p role="alert">{error}</p> : !sample && !url ? <p>Opening preview...</p> : <>
      {sample ? <p>Local test sample. No patient data or documents. Choose a decision to test the customer status.</p>
        : <img className={styles.preview} src={url} alt="Submitted prescription" />}
      <div className={styles.row}>
        <button disabled={busy} onClick={() => decide("REJECTED")}>Reject</button>
        <button disabled={busy} onClick={() => decide("APPROVED")}>Approve</button>
      </div>
    </>}
  </div>;
}

export function PrescriptionQueue() {
  const [data, setData] = useState<Batch>();
  const [page, setPage] = useState(1);
  const [version, reset] = useState(0);
  const [selected, select] = useState("");
  const [failed, fail] = useState(false);
  function refresh() { reset(v => v + 1); }
  useEffect(() => {
    let active = true;
    select(""); fail(false); setData(undefined);
    reviewRequest("?page=" + page).then(async response => {
      if (!response.ok) throw Error();
      const batch: Batch = await response.json();
      if (!active) return;
      if (page > 1 && !batch.items.length) setPage(page - 1);
      else setData(batch);
    }).catch(() => { if (active) fail(true); });
    return () => { active = false; };
  }, [page, version]);

  return <section className={"admin-card " + styles.queue}>
    <div className={styles.row}><h2>{data?.sample ? "Test samples" : "Awaiting review"}</h2><button onClick={refresh}>Refresh</button></div>
    {failed ? <p role="alert">Queue unavailable. Check access and refresh.</p> :
      !data ? <p>Loading...</p> : !data.items.length ? <p>No submissions waiting for review.</p> :
      data.items.map(item => <article key={item.id}>
        <div className={styles.row}>
          <div><strong>Submission {item.id.slice(0, 8)}</strong><br />
            <small>{new Date(item.submitted_at).toLocaleString()}</small></div>
          <button aria-expanded={selected === item.id} onClick={() => select(selected === item.id ? "" : item.id)}>
            {selected === item.id ? "Close" : "Review"}
          </button>
        </div>
        {selected === item.id && <Review sample={data.sample} item={item} refresh={refresh} />}
      </article>)}
    {data && (page > 1 || data.has_more) && <div className={styles.row}>
      <button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
      Page {page}
      <button disabled={!data.has_more} onClick={() => setPage(page + 1)}>Next</button>
    </div>}
  </section>;
}
