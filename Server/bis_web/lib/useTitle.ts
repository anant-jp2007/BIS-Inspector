"use client";
import { useEffect } from "react";

/** Sets the browser tab title; re-applied after hydration because Next resets <title> from metadata. */
export function useTitle(title?: string) {
  useEffect(() => {
    const t = title ? `${title} · BIS Inspector` : "BIS Inspector";
    document.title = t;
    const id = setTimeout(() => { document.title = t; }, 300);
    return () => clearTimeout(id);
  }, [title]);
}
