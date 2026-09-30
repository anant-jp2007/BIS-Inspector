"use client";

import { usePathname } from "next/navigation";
import Nav from "./Nav";
import { useAuth } from "./providers";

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
