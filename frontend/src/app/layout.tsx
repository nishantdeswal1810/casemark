import type { Metadata } from "next";
import { Inter } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });

export const metadata: Metadata = {
  title: "Casemark",
  description: "Grounded case memos from messy legal documents.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={inter.variable}>
      <body className="min-h-screen bg-background font-sans antialiased">
        <header className="border-b sticky top-0 z-30 bg-background/80 backdrop-blur">
          <div className="container flex h-14 items-center justify-between">
            <Link href="/library" className="font-semibold tracking-tight">
              Casemark
              <span className="ml-2 rounded-full bg-primary/10 px-2 py-0.5 text-[10px] uppercase tracking-widest text-primary">
                case memos
              </span>
            </Link>
            <nav className="flex items-center gap-1 text-sm">
              {(
                [
                  ["Library", "/library"],
                  ["Upload", "/upload"],
                  ["Memos", "/drafts"],
                  ["Playbook", "/playbook"],
                  ["Metrics", "/metrics"],
                ] as const
              ).map(([label, href]) => (
                <Link
                  key={href}
                  href={href}
                  className="rounded-md px-3 py-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
                >
                  {label}
                </Link>
              ))}
            </nav>
          </div>
        </header>
        <main className="container py-6">{children}</main>
      </body>
    </html>
  );
}
