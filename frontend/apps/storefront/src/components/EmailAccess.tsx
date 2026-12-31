"use client";

import { useState, type FormEvent } from "react";
import { createStoreAccount, signInCustomer } from "@/lib/customer-session";
import { GoogleSignIn } from "./GoogleSignIn";
import { Icon } from "./Icon";

const google = process.env.NEXT_PUBLIC_GOOGLE_SIGN_IN_ENABLED === "true";
const passwordSignup = process.env.NEXT_PUBLIC_EMAIL_SIGNUP_ENABLED === "true";
type Props = { path: "/login" | "/checkout"; denied: boolean; onJoined: () => void };
type Step = "email" | "create" | "unavailable";

export function EmailAccess({ path, denied, onJoined }: Props) {
  const [email, setEmail] = useState("");
  const [step, setStep] = useState<Step>("email");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const unavailable = () => setError("Sign-in is temporarily unavailable. Please try again.");

  async function run(action: () => Promise<void>) {
    if (pending) return;
    setPending(true);
    setError("");
    try { await action(); }
    catch { unavailable(); }
    finally { setPending(false); }
  }

  async function discover() {
    const response = await fetch("/api/v1/customers/discovery", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email }),
      signal: AbortSignal.timeout(12000),
    });
    if (response.status === 429) return setError("Too many attempts. Please try again in a minute.");
    if (response.status === 422) return setError("Check your email address and try again.");
    if (!response.ok) throw new Error();
    const result = await response.json();
    if (result.method === "email" || result.method === "google") {
      await signInCustomer(path, result.method === "google" ? "google-login" : "email", email);
    } else {
      setStep(result.method === "create" && (google || passwordSignup) ? "create" : "unavailable");
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void run(discover);
  }

  function reset() {
    setStep("email");
    setError("");
  }

  return <div className="email-access" aria-busy={pending}>
    {denied && step === "email" && <section className="account-invite">
      <strong>This account isn't active with this store.</strong>
      {passwordSignup && <><p>New here? Join with your verified email.</p>
        <button className="button button-primary" disabled={pending} onClick={() => void run(async () => {
          if (await createStoreAccount()) onJoined();
          else setError("We couldn't create your account. Please contact this store.");
        })}>Create account with this email</button></>}
    </section>}
    {step === "email" && <form onSubmit={submit}>
        <label htmlFor="customer-email">{denied ? "Use another email address" : "Email address"}</label>
        <input id="customer-email" type="email" autoComplete="email" inputMode="email"
          autoCapitalize="none" spellCheck={false} required maxLength={254} placeholder="you@example.com"
          disabled={pending} value={email} onChange={e => setEmail(e.target.value.trim())}/>
      <button className="button button-primary" type="submit" disabled={pending}>
        {pending ? "Please wait..." : "Continue"} <Icon name="arrow" />
      </button>
    </form>}
    {step === "create" && <section className="account-invite">
      <strong>New to this store?</strong>
      <p>We couldn't find a store account for {email}.</p>
      <button className="button button-primary" disabled={pending}
        onClick={() => void run(() => signInCustomer(path, google ? "google" : "register", email))}>Create account{google && " with Google"}</button>
      {passwordSignup && <div className="email-switch"><button disabled={pending}
        onClick={() => void run(() => signInCustomer(path, "email", email))}>Use an existing password</button></div>}
    </section>}
    {step === "unavailable" && <p role="alert">This account isn't available. Please contact the store.</p>}
    {error && <p className="auth-error" role="alert">{error}</p>}
    {step !== "email" && <div className="email-switch">
      <button disabled={pending} onClick={reset}>Change email</button>
    </div>}
    {google && step === "email" && <>
      <div className="login-divider"><span>or</span></div>
      <GoogleSignIn path={path} disabled={pending} onError={unavailable}/>
    </>}
  </div>;
}
