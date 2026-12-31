import { useState } from "react";
import { signInCustomer } from "@/lib/customer-session";

type Props = { path: "/login" | "/checkout"; disabled?: boolean; onError: () => void };

export function GoogleSignIn({ path, disabled, onError }: Props) {
  const [pending, setPending] = useState(false);
  if (process.env.NEXT_PUBLIC_GOOGLE_SIGN_IN_ENABLED !== "true") return null;
  return <button type="button" className="google-sign-in" disabled={disabled || pending}
    onClick={async () => {
      setPending(true);
      try { await signInCustomer(path, "google"); }
      catch { setPending(false); onError(); }
    }}>
    {pending ? "Opening Google..." : "Continue with Google"}
  </button>;
}
