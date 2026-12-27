"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { customerProfile } from "@/lib/customer-session";

export default function ProfilePage() {
  const [profile, setProfile] = useState<{name?: string; email?: string} | null>();
  useEffect(() => { customerProfile().then(setProfile).catch(() => setProfile(null)); }, []);
  return <section className="shell shop-page"><h1 className="page-title">My profile</h1>
    <article className="checkout-panel">{profile === undefined ? "Loading profile…" : profile ?
      <><h2>{profile.name || "Store account"}</h2><p>{profile.email}</p><Link href="/orders">View my orders</Link></>
      : <Link href="/login">Sign in to view your profile</Link>}</article></section>;
}
