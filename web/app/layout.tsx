import type { Metadata } from "next";
import { Geist } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Sundew benchmark",
  description: "How well a QA agent finds planted bugs, measured on apps it was not developed against.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable}`}>
      <body>
        <header>
          <div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-6">
            <Link href="/" className="text-lg font-medium tracking-[-0.01em] text-heading no-underline">Sundew</Link>
            <nav aria-label="Sections" className="flex gap-6 text-sm">
              <Link href="/#results" className="text-body no-underline hover:text-heading">Results</Link>
              <Link href="/#passes" className="text-body no-underline hover:text-heading">Every pass</Link>
              <Link href="/case-study" className="text-body no-underline hover:text-heading">Case study</Link>
            </nav>
          </div>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
