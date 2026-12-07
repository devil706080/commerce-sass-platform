"use client";

import { customerSession, signInCustomer, signOutCustomer } from "@/lib/customer-session";
import { useEffect, useState } from "react";
import Link from "next/link";
import { Icon } from "./Icon";

type Status = "checking" | "guest" | "authenticated" | "denied" | "error";

export function CustomerSignIn() {
  const [status, setStatus] = useState<Status>("checking");

  useEffect(() => {
    let active = true;
    void customerSession().then(status => {
      if (!active) return;
      setStatus(status === "ready" ? "authenticated" : status);
    }).catch(() => { if (active) setStatus("error"); });
    return () => { active = false; };
  }, []);

  async function signIn() {
    setStatus("checking");
    try { await signInCustomer("/login"); }
    catch { setStatus("error"); }
  }

  async function signOut() {
    try { await signOutCustomer(); }
    catch { setStatus("error"); }
  }

  if (status === "authenticated") {
    return <div className="auth-success"><span>✓</span><h2>You are signed in</h2><p>You can continue shopping with this store account.</p><Link className="button button-primary" href="/">Continue shopping</Link><button type="button" className="text-button" onClick={signOut}>Sign out</button></div>;
  }

  return (
    <div className="auth-actions">
      {status === "denied" && <p className="auth-error" role="alert">This account is not registered with this store.</p>}
      <button className="keycloak-button" type="button" onClick={signIn} disabled={status === "checking" || status === "error"}>
        <span className="keycloak-mark"><Icon name="shield" /></span>
        <span><strong>{status === "checking" ? "Checking secure sign-in…" : "Continue to sign in"}</strong><small>Authorization Code + PKCE</small></span>
        <Icon name="arrow" />
      </button>
      {status === "error" && <p className="auth-error" role="alert">Secure sign-in is not configured or is temporarily unavailable.</p>}
      <p className="auth-privacy"><Icon name="shield" /> Your password is entered only on the identity provider page, never in this storefront.</p>
    </div>
  );
}
