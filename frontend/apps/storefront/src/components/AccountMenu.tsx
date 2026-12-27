"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { customerSession, signOutCustomer } from "@/lib/customer-session";
import { Icon } from "./Icon";

export function AccountMenu() {
  const menu = useRef<HTMLDetailsElement>(null);
  const [status, setStatus] = useState("checking");
  useEffect(() => {
    function close(event: PointerEvent) {
      if (menu.current && !menu.current.contains(event.target as Node)) menu.current.open = false;
    }
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);
  return <details ref={menu} className="account-menu" onToggle={e => {
    if (e.currentTarget.open) customerSession().then(setStatus).catch(() => setStatus("error"));
  }} onKeyDown={e => { if (e.key === "Escape" && menu.current) {
    menu.current.open = false; menu.current.querySelector("summary")?.focus();
  } }}>
    <summary className="account-link" aria-label="Account"><Icon name="user" /><span>Account</span></summary>
    <div className="account-options" onClick={() => { if (menu.current) menu.current.open = false; }}>
      {status === "ready" ? <><Link href="/profile">My profile</Link><Link href="/orders">My orders</Link>
        <button onClick={() => signOutCustomer().catch(() => setStatus("error"))}>Sign out</button></>
        : status === "checking" ? "Checking account…" : <Link href="/login">Sign in</Link>}
    </div>
  </details>;
}
