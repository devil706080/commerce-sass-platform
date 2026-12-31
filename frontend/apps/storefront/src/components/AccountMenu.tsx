"use client";
import { NotificationBell } from "@commerce-saas/ui/NotificationBell";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { customerAccessToken, customerSession, signOutCustomer } from "@/lib/customer-session";
import { Icon } from "./Icon";

export function AccountMenu() {
  const menu = useRef<HTMLDetailsElement>(null);
  const [prescriptions, setPrescriptions] = useState(false);
  async function openAccount() {
    setPrescriptions(false);
    const session = await customerSession();
    setStatus(session);
    if (session === "ready") {
      const token = await customerAccessToken();
      const response = await fetch("/api/v1/prescriptions", {
        cache: "no-store", headers: { Authorization: "Bearer " + token },
      }).catch(() => null);
      setPrescriptions(response?.ok === true);
    }
  }
  const [status, setStatus] = useState("checking");
  useEffect(() => {
    customerSession().then(setStatus).catch(() => setStatus("error"));
    function close(event: PointerEvent) {
      if (menu.current && !menu.current.contains(event.target as Node)) menu.current.open = false;
    }
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);
  return <><details ref={menu} className="account-menu" onToggle={e => {
    if (e.currentTarget.open) openAccount().catch(() => setStatus("error"));
  }} onKeyDown={e => { if (e.key === "Escape" && menu.current) {
    menu.current.open = false; menu.current.querySelector("summary")?.focus();
  } }}>
    <summary className="account-link" aria-label="Account"><Icon name="user" /><span>Account</span></summary>
    <div className="account-options" onClick={() => { if (menu.current) menu.current.open = false; }}>
      {status === "ready" ? <><Link href="/profile">My profile</Link><Link href="/orders">My orders</Link>
        {prescriptions && <Link href="/prescriptions">My prescriptions</Link>}
        <button onClick={() => signOutCustomer().catch(() => setStatus("error"))}>Sign out</button></>
        : status === "checking" ? "Checking account…" : <Link href="/login">Sign in</Link>}
    </div>
  </details>
    {status === "ready" && <NotificationBell productsEndpoint="/api/v1/orders" endpoint="/api/v1/notifications"
      accessToken={customerAccessToken} orderHref={id => "/orders?order_id=" + encodeURIComponent(id)}/>}
  </>;
}
