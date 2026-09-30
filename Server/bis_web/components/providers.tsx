"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, getToken, setToken } from "@/lib/api";
import type { BasketItem, Recommendation, User } from "@/lib/types";

/* ------------------------------------------------------------------ auth */
type AuthState = {
  user: User | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (b: { name: string; email: string; password: string; organization?: string }) => Promise<void>;
  logout: () => Promise<void>;
};
const AuthCtx = createContext<AuthState | null>(null);

export function useAuth() {
  const ctx = useContext(AuthCtx);
  if (!ctx) throw new Error("useAuth outside provider");
  return ctx;
}

/* ---------------------------------------------------------------- basket */
type BasketState = {
  items: BasketItem[];
  has: (is: string) => boolean;
  add: (r: Recommendation | BasketItem) => void;
  remove: (is: string) => void;
  toggle: (r: Recommendation | BasketItem) => void;
  clear: () => void;
  open: boolean;
  setOpen: (v: boolean) => void;
};
const BasketCtx = createContext<BasketState | null>(null);

export function useBasket() {
  const ctx = useContext(BasketCtx);
  if (!ctx) throw new Error("useBasket outside provider");
  return ctx;
}

const LOCAL_BASKET = "bis_basket_v2";

function toItem(r: Recommendation | BasketItem): BasketItem {
  // Everything the basket needs is already on the recommendation: no extra API request.
  return {
    is_number: r.is_number, title: r.title, type: r.type || "general", type_label: r.type_label || "General",
    indexed: !!r.indexed, year: r.year, reason: r.reason, dept: r.dept, committee: r.committee,
    confidence: r.confidence, matched_section: r.matched_section, latest_edition: r.latest_edition,
  };
}

function readLocal(): BasketItem[] {
  try { const v = JSON.parse(window.localStorage.getItem(LOCAL_BASKET) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; }
}
function writeLocal(items: BasketItem[]) {
  try { window.localStorage.setItem(LOCAL_BASKET, JSON.stringify(items)); } catch {}
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const [items, setItems] = useState<BasketItem[]>([]);
  const [open, setOpen] = useState(false);
  const syncTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const userRef = useRef<User | null>(null);
  useEffect(() => { userRef.current = user; }, [user]);

  const loadServerBasket = useCallback(async (local: BasketItem[]) => {
    try {
      const res = await api.basket();
      const merged = [...res.items];
      for (const x of local) if (!merged.some((m) => m.is_number === x.is_number)) merged.push(x);
      setItems(merged);
      writeLocal(merged);
      if (merged.length !== res.items.length) api.saveBasket(merged).catch(() => {});
    } catch {}
  }, []);

  useEffect(() => {
    const local = readLocal();
    setItems(local);
    if (!getToken()) { setReady(true); return; }
    api.me()
      .then((r) => { setUser(r.user); return loadServerBasket(local); })
      .catch(() => setToken(null))
      .finally(() => setReady(true));
  }, [loadServerBasket]);

  const persist = useCallback((next: BasketItem[]) => {
    writeLocal(next);
    if (!userRef.current) return;
    if (syncTimer.current) clearTimeout(syncTimer.current);
    syncTimer.current = setTimeout(() => { api.saveBasket(next).catch(() => {}); }, 500);
  }, []);

  const update = useCallback((fn: (prev: BasketItem[]) => BasketItem[]) => {
    setItems((prev) => { const next = fn(prev); persist(next); return next; });
  }, [persist]);

  const basket = useMemo<BasketState>(() => ({
    items,
    has: (is) => items.some((x) => x.is_number === is),
    add: (r) => update((prev) => (prev.some((x) => x.is_number === r.is_number) ? prev : [...prev, toItem(r)])),
    remove: (is) => update((prev) => prev.filter((x) => x.is_number !== is)),
    toggle: (r) => update((prev) => (prev.some((x) => x.is_number === r.is_number)
      ? prev.filter((x) => x.is_number !== r.is_number) : [...prev, toItem(r)])),
    clear: () => update(() => []),
    open, setOpen,
  }), [items, update, open]);

  const auth = useMemo<AuthState>(() => ({
    user, ready,
    login: async (email, password) => {
      const r = await api.login({ email, password });
      setToken(r.token); setUser(r.user);
      await loadServerBasket(readLocal());
    },
    signup: async (b) => {
      const r = await api.signup(b);
      setToken(r.token); setUser(r.user);
      const local = readLocal();
      if (local.length) await api.saveBasket(local).catch(() => {});
    },
    logout: async () => {
      await api.logout().catch(() => {});
      setToken(null); setUser(null);
      setItems([]); writeLocal([]);
    },
  }), [user, ready, loadServerBasket]);

  return (
    <AuthCtx.Provider value={auth}>
      <BasketCtx.Provider value={basket}>{children}</BasketCtx.Provider>
    </AuthCtx.Provider>
  );
}
