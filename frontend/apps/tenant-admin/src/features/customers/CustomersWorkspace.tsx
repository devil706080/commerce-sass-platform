"use client";

import { useEffect, useState, type FormEvent } from "react";
import { getAccessToken } from "@/lib/keycloak";

type Customer = { subject: string; email: string; status: string };
const endpoint = "/api/tenant/identity/api/v1/customers";
const pageSize = 50;

async function request(path = "", init?: RequestInit) {
  const response = await fetch(endpoint + path, {
    ...init, cache: "no-store",
    headers: { Authorization: `Bearer ${await getAccessToken()}`, "Content-Type": "application/json" },
  });
  if (response.status === 403) throw new Error("Tenant owner or admin access is required.");
  if (!response.ok) throw new Error("Customer request failed. Check the account details and try again.");
  return response.json();
}

export function CustomersWorkspace() {
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [hasMore, setHasMore] = useState(false);

  async function load(after = "") {
    setBusy(true);
    setError("");
    try {
      const page: Customer[] = await request(`?after=${encodeURIComponent(after)}&limit=${pageSize}`);
      setCustomers(current => after ? [...current, ...page] : page);
      setHasMore(page.length === pageSize);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Customers unavailable.");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => { void load(); }, []);

  async function enroll(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form));
    setBusy(true);
    setError("");
    try {
      await request("", { method: "POST", body: JSON.stringify(data) });
      form.reset();
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Customer enrollment failed.");
      setBusy(false);
    }
  }

  return <section>
    {error && <p role="alert">{error}</p>}
    <form onSubmit={enroll}>
      <h2>Register a customer</h2>
      <p>Use the existing account?s user ID and email from Keycloak.</p>
      <label>Keycloak user ID <input name="subject" required pattern="[0-9a-fA-F-]{36}" maxLength={36} /></label>
      <label>Email <input name="email" type="email" required maxLength={320} /></label>
      <button type="submit" className="secondary-button" disabled={busy}>Register customer</button>
    </form>
    <h2>Registered customers</h2>
    <table aria-label="Registered customers">
      <thead><tr><th scope="col">Email</th><th scope="col">Keycloak user ID</th><th scope="col">Status</th></tr></thead>
      <tbody>{customers.map(customer => <tr key={customer.subject}><td>{customer.email}</td><td>{customer.subject}</td><td>{customer.status}</td></tr>)}</tbody>
    </table>
    {hasMore && <button type="button" disabled={busy} onClick={() => void load(customers.at(-1)?.subject)}>Load more</button>}
  </section>;
}
