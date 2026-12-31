"use client";

import { customerSession, signOutCustomer } from "@/lib/customer-session";
import { useEffect, useState } from "react";
import Link from "next/link";
import { EmailAccess } from "./EmailAccess";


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

  async function signOut() {
    try { await signOutCustomer(); }
    catch { setStatus("error"); }
  }

  if (status === "authenticated") {
    return <div className="auth-success"><span>✓</span><h2>You are signed in</h2><p>You can continue shopping with this store account.</p><Link className="button button-primary" href="/orders">My orders</Link><button type="button" className="text-button" onClick={signOut}>Sign out</button></div>;
  }

  if (status === "checking") return <p role="status">Checking your account...</p>;
  if (status === "error") return <p role="alert">Sign-in was interrupted.{" "}
    <button className="text-button" onClick={() => window.location.replace("/login")}>Try again</button></p>;
  return <EmailAccess path="/login" denied={status === "denied"} onJoined={() => window.location.reload()}/>;
}
