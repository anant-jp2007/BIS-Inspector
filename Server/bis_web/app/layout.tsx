import type { Metadata } from "next";
import Shell from "@/components/Shell";
import BasketDrawer from "@/components/BasketDrawer";
import { Providers } from "@/components/providers";
import { Caveat } from "next/font/google";
import "./globals.css";

const hand = Caveat({ subsets: ["latin"], weight: ["400", "600"], variable: "--font-hand", display: "swap" });

export const metadata: Metadata = {
  title: "BIS Inspector",
  description: "BIS Inspector: finds the right Indian Standards, checks tenders against them and drafts tender specifications.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className={hand.variable}>
      <body>
        <Providers>
          <Shell>{children}</Shell>
          <BasketDrawer />
        </Providers>
      </body>
    </html>
  );
}
