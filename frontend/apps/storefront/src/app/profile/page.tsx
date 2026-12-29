"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { paginate } from "../../../../../packages/ui/pagination";
import { Icon } from "@/components/Icon";
import { DeliveryFields } from "@/components/DeliveryFields";
import { customerSession, customerName } from "@/lib/customer-session";
import { newAddress, normalizePhone, profileRequest, type Profile, type SavedAddress } from "@/lib/profile";
import styles from "./profile.module.css";

const addressTypes = ["Home", "Work", "Other"];
const perPage = 5;

function AddressType({ label }: { label: string }) {
  return <><Icon name={label === "Home" ? "home" : label === "Work" ? "briefcase" : "location"} />{label}</>;
}

function matches(item: SavedAddress, filter: string, query: string) {
  const { recipient, address_line, city, postal_code, region } = item.address;
  if (filter && item.label !== filter) return false;
  const phrase = query.trim().toLowerCase();
  return [recipient, item.label, item.label === "Work" ? "office" : "", address_line, city, region, postal_code]
    .some(value => value.toLowerCase().includes(phrase));
}

export default function ProfilePage() {
  const [profile, setProfile] = useState<Profile>();
  const [guest, setGuest] = useState(false);
  const [draft, setDraft] = useState<SavedAddress>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [filter, setFilter] = useState("");
  const [query, setQuery] = useState("");
  const [requested, setRequested] = useState(1);
  const heading = useRef<HTMLHeadingElement>(null);
  const filtered = (profile?.addresses ?? []).filter(item => matches(item, filter, query));
  const { rows, page, pages, numbers, start, end } = paginate(filtered, requested, perPage);

  function focusBook() {
    requestAnimationFrame(() => {
      heading.current?.focus({ preventScroll: true });
      heading.current?.scrollIntoView({ block: "start" });
    });
  }

  function goToPage(number: number) {
    setRequested(number);
    focusBook();
  }

  function resetFilters() {
    setQuery("");
    setFilter("");
    setRequested(1);
  }

  useEffect(() => {
    let active = true;
    async function load() {
      if (await customerSession() !== "ready") {
        if (active) setGuest(true);
        return;
      }
      const data = await profileRequest();
      const name = data.name ?? await customerName();
      if (active) setProfile({ ...data, name });
    }
    load().catch(() => { if (active) setError("Could not load your profile. Refresh to try again."); });
    return () => { active = false; };
  }, []);

  async function save(action: () => Promise<Profile>, message: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const data = await action();
      setProfile({ ...data, name: data.name ?? profile?.name ?? null });
      if (draft) {
        const saved = data.addresses.find(item => draft.id ? item.id === draft.id :
          !profile?.addresses.some(existing => existing.id === item.id));
        if (saved) {
          const keep = matches(saved, filter, query);
          if (!keep) resetFilters();
          const list = keep ? data.addresses.filter(item => matches(item, filter, query)) : data.addresses;
          setRequested(Math.floor(list.indexOf(saved) / perPage) + 1);
        }
        focusBook();
      } else {
        const remaining = data.addresses.filter(item => matches(item, filter, query));
        setRequested(paginate(remaining, page, perPage).page);
      }
      setDraft(undefined);
      setNotice(message);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not save changes.");
    } finally { setBusy(false); }
  }

  function edit(item?: SavedAddress) {
    setNotice("");
    setError("");
    setDraft(item);
    focusBook();
  }

  return <section className={`shell shop-page ${styles.page}`}>
    <div className={styles.heading}>
      <h1 className="page-title">My profile</h1>
      {profile && <Link href="/orders">View my orders &rarr;</Link>}
    </div>
    {!profile ? guest ? <Link className="button button-primary" href="/login">Sign in to view your profile</Link>
      : <p role="status">{error || "Loading profile..."}</p> :
      <div className={styles.layout}>
        <form className="checkout-panel" onSubmit={event => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          void save(() => profileRequest("profile", "PUT", {
            name: data.get("name"), phone: normalizePhone(String(data.get("phone"))),
          }), "Profile updated.");
        }}>
          <h2>Personal details</h2>
          <fieldset className="checkout-fields" disabled={busy || !!draft}>
            <label>Full name<input required maxLength={150} name="name" autoComplete="name" defaultValue={profile.name ?? ""} /></label>
            <label>Email for sign-in<input readOnly value={profile.email} type="email" /></label>
            <label>Phone (optional)<input type="tel" name="phone" maxLength={24} autoComplete="tel" defaultValue={profile.phone ?? ""} /></label>
            <button className="button button-primary">Save profile</button>
          </fieldset>
          {!draft && <p role={error ? "alert" : "status"}>{error || notice}</p>}
        </form>
        <section className="checkout-panel">
          <div className={styles.heading}>
            <h2 ref={heading} tabIndex={-1} className={styles.bookTitle}>{draft ? draft.id ? "Edit address" : "New address" : "Saved addresses"}</h2>
            {!draft && <button className="button button-secondary" disabled={busy}
              onClick={() => edit({ id: "", label: "Home", is_default: !profile.addresses.length,
                address: { ...newAddress(), recipient: profile.name ?? "", phone: profile.phone ?? "" } })}>+ Add address</button>}
          </div>
          {draft ? <form onSubmit={event => {
            event.preventDefault();
            void save(() => profileRequest(draft.id ? `addresses/${draft.id}` : "addresses", draft.id ? "PUT" : "POST", {
              label: draft.label, is_default: draft.is_default,
              address: { ...draft.address, phone: normalizePhone(draft.address.phone) },
            }), "Address saved.");
          }}>
            <fieldset disabled={busy}>
              <div className={styles.types} role="group" aria-label="Address label">
                {addressTypes.map(label => <button key={label} type="button"
                  aria-pressed={draft.label === label} onClick={() => setDraft({ ...draft, label })}><AddressType label={label} /></button>)}
              </div>
              <DeliveryFields address={draft.address} update={address =>
                setDraft({ ...draft, address })} />
              <label className={styles.check}><input type="checkbox" checked={draft.is_default}
                disabled={!profile.addresses.length || profile.addresses.some(a => a.id === draft.id && a.is_default)}
                onChange={event => setDraft({ ...draft, is_default: event.target.checked })} /> Default delivery address</label>
              {error && <p role="alert">{error}</p>}
              <div className={styles.heading}>
                <button type="button" className="button button-secondary" onClick={() => edit()}>Cancel</button>
                <button className="button button-primary">Save address</button>
              </div>
            </fieldset>
          </form> : !profile.addresses.length ? <p>Save your first address to fill in delivery details automatically at checkout.</p> :
            <>
              <label className={styles.search}>
                <Icon name="search" />
                <input type="search" aria-label="Search saved addresses" placeholder="Search by name, city or PIN code"
                  value={query} onChange={event => { setQuery(event.target.value); setRequested(1); }} />
              </label>
              <div className={styles.types} role="group" aria-label="Filter addresses">
                {["", ...addressTypes].map(label => <button type="button" key={label} aria-pressed={filter === label}
                  onClick={() => { setFilter(label); setRequested(1); }}>
                  {label ? <AddressType label={label} /> : "All"}
                </button>)}
              </div>
              <div className={styles.results}>
                <small role="status">{filtered.length ? <>{start + 1}&ndash;{end} of {filtered.length} {filtered.length === 1 ? "address" : "addresses"}</> : "No matching addresses"}</small>
                {(filter || query) && <button type="button" onClick={resetFilters}>Clear filters</button>}
              </div>
              {rows.map(item => <article className={styles.card} key={item.id} data-default={item.is_default}>
              <div className={styles.cardTitle}>
                <strong><AddressType label={item.label} /></strong>{item.is_default && <span>Default</span>}
              </div>
              <address><b>{item.address.recipient}</b><br />{item.address.address_line}<br />
                {item.address.city}, {item.address.region} {item.address.postal_code}, {item.address.country_code}
                {item.address.phone && <><br />{item.address.phone}</>}</address>
              <fieldset className={styles.actions} disabled={busy}>
                <button onClick={() => edit(item)}>Edit</button>
                {!item.is_default && <button onClick={() => void save(() => profileRequest(`addresses/${item.id}`, "PUT",
                  { label: item.label, address: item.address, is_default: true }), "Default address updated.")}>Make default</button>}
                <button onClick={() => { if (window.confirm("Remove this saved address?")) void save(() =>
                  profileRequest(`addresses/${item.id}`, "DELETE"), "Address removed."); }}>Remove</button>
              </fieldset>
            </article>)}
              {pages > 1 && <nav className="list-pages" aria-label="Address pages">
                <span>Page {page} of {pages}</span>
                <div>
                  <button type="button" disabled={page === 1} onClick={() => goToPage(page - 1)}>Previous</button>
                  {numbers.map(number => <button key={number} type="button"
                    aria-current={page === number ? "page" : undefined}
                    onClick={() => goToPage(number)}>{number}</button>)}
                  <button type="button" disabled={page === pages} onClick={() => goToPage(page + 1)}>Next</button>
                </div>
              </nav>}
            </>}
        </section>
      </div>}
  </section>;
}
