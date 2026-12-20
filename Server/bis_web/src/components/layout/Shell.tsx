"use client";

import { usePathname } from "next/navigation";
import Nav from "@/components/layout/Nav";
import { useAuth } from "@/components/layout/providers";

/** App chrome (sidebar + padded main) everywhere except the full-width storytelling landing page. */
export default function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const { user, ready } = useAuth();
  const landing = pathname === "/welcome" || (pathname === "/" && (!ready || !user));
  if (landing) return <main>{children}</main>;
  return (
    <>
      <Nav />
      <main className="app-main">{children}</main>
    </>
  );
}
