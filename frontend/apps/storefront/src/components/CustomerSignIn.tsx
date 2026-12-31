"use client";

import { customerSession } from "@/lib/customer-session";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { EmailAccess } from "./EmailAccess";

type Status = "checking" | "guest" | "denied" | "error";

export function CustomerSignIn() {
  const router = useRouter();
  const [status, setStatus] = useState<Status>("checking");

  useEffect(() => {
    let active = true;
    void customerSession().then(status => {
      if (!active) return;
      if (status === "ready") router.replace("/");
      else setStatus(status);
    }).catch(() => { if (active) setStatus("error"); });
    return () => { active = false; };
  }, [router]);

  if (status === "checking") return <p role="status">Checking your account...</p>;
  if (status === "error") return <p role="alert">Sign-in was interrupted.{" "}
    <button className="text-button" onClick={() => window.location.replace("/login")}>Try again</button></p>;
  return <EmailAccess path="/login" denied={status === "denied"} onJoined={() => router.replace("/")}/>;
}
