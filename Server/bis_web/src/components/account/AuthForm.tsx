"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/layout/providers";
import { ErrorBox, Spinner } from "@/components/ui/ui";

export default function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const { login, signup } = useAuth();
  const router = useRouter();
  const [f, setF] = useState({ name: "", email: "", password: "", organization: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      if (mode === "login") await login(f.email, f.password);
      else await signup(f);
      router.push("/");
    } catch (err: any) { setError(err.message); } finally { setBusy(false); }
  };

  return (
    <div className="mx-auto mt-8 grid max-w-4xl overflow-hidden rounded-2xl border border-[var(--line)] bg-white md:grid-cols-2">
      <div className="hidden bg-[var(--blue)] p-8 text-white md:block">
        <div className="text-[11px] uppercase tracking-[.16em] text-white/60">BIS Inspector</div>
        <h2 className="display-font mt-4 text-3xl leading-tight">Standards-backed procurement, from requirement to tender.</h2>
        <ul className="mt-6 space-y-2.5 text-sm text-white/80">
          <li>• Your chats and recommended standards are saved</li>
          <li>• Tender basket follows you across sessions</li>
          <li>• Tender drafts, generated PDFs and analyses in one place</li>
        </ul>
      </div>
      <form onSubmit={submit} className="space-y-4 p-8">
        <div>
          <h1 className="display-font text-2xl">{mode === "login" ? "Sign in" : "Create your account"}</h1>
          <p className="mt-1 text-sm text-black/55">{mode === "login" ? "Welcome back." : "Takes less than a minute."}</p>
        </div>
        {mode === "signup" && (
          <>
            <div><label className="field-label" htmlFor="name">Full name</label><input id="name" required value={f.name} onChange={set("name")} className="field" autoComplete="name" /></div>
            <div><label className="field-label" htmlFor="org">Organisation <span className="font-normal text-black/40">(optional)</span></label><input id="org" value={f.organization} onChange={set("organization")} className="field" placeholder="e.g. PWD Rajasthan" /></div>
          </>
        )}
        <div><label className="field-label" htmlFor="email">Email</label><input id="email" type="email" required value={f.email} onChange={set("email")} className="field" autoComplete="email" /></div>
        <div><label className="field-label" htmlFor="pw">Password</label><input id="pw" type="password" required minLength={6} value={f.password} onChange={set("password")} className="field" autoComplete={mode === "login" ? "current-password" : "new-password"} />
          {mode === "signup" && <div className="mt-1 text-[11px] text-black/45">At least 6 characters.</div>}</div>
        {error && <ErrorBox message={error} />}
        <button disabled={busy} className="w-full rounded-xl bg-[var(--blue)] py-3 text-sm font-medium text-white disabled:opacity-50">{busy ? <Spinner /> : mode === "login" ? "Sign in" : "Create account"}</button>
        <p className="text-center text-sm text-black/55">
          {mode === "login" ? <>New here? <Link href="/signup" className="text-[var(--blue)]">Create an account</Link></> : <>Already registered? <Link href="/login" className="text-[var(--blue)]">Sign in</Link></>}
        </p>
      </form>
    </div>
  );
}
