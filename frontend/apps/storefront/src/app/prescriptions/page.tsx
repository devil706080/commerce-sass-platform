"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { customerAccessToken } from "@/lib/customer-session";
import styles from "./page.module.css";

type Submission = { id: string; submitted_at: string; status: "PENDING" | "APPROVED" | "REJECTED" };
type History = { sample?: boolean; items: Submission[]; has_more: boolean };
const labels = { PENDING: "Awaiting review", APPROVED: "Approved", REJECTED: "Rejected" };

export default function Prescriptions() {
  const [history, setHistory] = useState<History>();
  const [upload, setUpload] = useState<{ file: File; key: string }>();
  const [sampleKey, setSampleKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [version, refresh] = useState(0);

  useEffect(() => {
    let active = true;
    async function load() {
      const token = await customerAccessToken();
      const response = await fetch("/api/v1/prescriptions?page=" + page, {
        cache: "no-store", headers: { Authorization: "Bearer " + token },
      });
      if (!response.ok) throw Error();
      const data = await response.json();
      if (active) { setHistory(data); setError(""); }
    }
    function check() {
      load().catch(() => {
        if (active) { setHistory(undefined); setError("Prescriptions are unavailable for this account or store."); }
      });
    }
    check();
    window.addEventListener("focus", check);
    return () => { active = false; window.removeEventListener("focus", check); };
  }, [page, version]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const sample = history?.sample === true;
    if ((!sample && !upload) || busy) return;
    const key = sample ? sampleKey || crypto.randomUUID() : upload!.key;
    if (sample) setSampleKey(key);
    const form = event.currentTarget;
    setBusy(true);
    try {
      const response = await fetch("/api/v1/prescriptions", {
        method: "POST", body: sample ? undefined : upload!.file,
        headers: { Authorization: "Bearer " + await customerAccessToken(),
          ...(sample ? { "X-Review-Sample": "1" } : { "Content-Type": upload!.file.type }),
          "Idempotency-Key": key },
      });
      if ([401, 403, 404].includes(response.status)) {
        setHistory(undefined); setError("Access unavailable. Check your account and store."); return;
      }
      if (sample && !response.ok) throw Error();
      if ([400, 413, 415, 422].includes(response.status)) {
        setMessage("Choose a smaller, valid JPEG, PNG or WebP file."); return;
      }
      if (!response.ok) throw Error();
      form.reset(); setSampleKey(""); setUpload(undefined); setPage(1); refresh(v => v + 1);
      setMessage("Sent to this store for review.");
    } catch {
      setMessage(sample ? "Sample not confirmed. Please retry." : "Submission could not be confirmed. Retry with the same file selected.");
    } finally { setBusy(false); }
  }

  return <section className={"shell shop-page " + styles.page}>
    <Link href="/profile">My profile</Link>
    <h1 className="page-title">My prescriptions</h1>
    {!history ? <p role="status">{error || "Checking access..."}</p> : <>
      <form onSubmit={send}>
        {history.sample ? <>
          <h2>Test a prescription review</h2>
          <p>Local sample only. Send a fictional submission to this store's admin queue. No file or patient details are needed.</p>
        </> : <>
        <h2>Send for review</h2>
        <label>Prescription image (JPEG, PNG or WebP)
          <input type="file" accept="image/jpeg,image/png,image/webp" required disabled={busy}
            onChange={event => {
              const file = event.target.files?.[0];
              setMessage(""); setUpload(file ? { file, key: crypto.randomUUID() } : undefined);
            }} />
        </label>
        <label><input key={upload?.key} type="checkbox" required disabled={busy} /> Share this image with this store's tenant administrator for review.</label>
        </>}
        <button disabled={(!history.sample && !upload) || busy}>{busy ? "Sending..." : history.sample ? "Send test sample" : "Submit for review"}</button>
        {message && <p role="status">{message}</p>}
      </form>
      <div className={styles.row}><h2>Submission history</h2>
        <button onClick={() => refresh(v => v + 1)}>Refresh</button></div>
      {!history.items.length && <p>No prescriptions submitted yet.</p>}
      {history.items.map(item => <div key={item.id} className={styles.row}>
        <div><strong>Submission {item.id.slice(0, 8)}</strong><br />
          <small>{new Date(item.submitted_at).toLocaleString()}</small></div>
        <strong>{labels[item.status]}</strong>
      </div>)}
      {(page > 1 || history.has_more) && <div className={styles.row}>
        <button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
        Page {page}
        <button disabled={!history.has_more} onClick={() => setPage(page + 1)}>Next</button>
      </div>}
    </>}
  </section>;
}
