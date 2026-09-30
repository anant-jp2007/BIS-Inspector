import type { Metadata } from "next";
import "./globals.css";
import Link from "next/link";
import Nav from "@/components/Nav";

export const metadata: Metadata = { title: "BIS Standards" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-[#F6F6F2] text-[#171A1C]">
        <header className="border-b border-[#171A1C]/15 bg-[#F6F6F2]">
          <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-6">
            <Link href="/" className="font-serif text-lg tracking-tight">
              BIS <span className="text-[#2B4C6F]">Standards</span>
            </Link>
            <Nav />
          </div>
        </header>
        <main className="mx-auto max-w-5xl px-6 py-10">{children}</main>
      </body>
    </html>
  );
}