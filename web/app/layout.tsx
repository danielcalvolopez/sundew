import type { Metadata } from "next";
import { Geist } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });

function siteUrl(): string {
  if (process.env.SITE_URL) return process.env.SITE_URL;
  if (process.env.VERCEL_PROJECT_PRODUCTION_URL) return `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}`;
  return "http://localhost:3000";
}

const OG_IMAGE = {
  url: "/og.png",
  width: 1200,
  height: 630,
  alt: "Sundew benchmark: planted bugs, runs, and every miss published",
};

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl()),
  title: "Sundew benchmark",
  description: "How well a QA agent finds planted bugs, measured on apps it was not developed against.",
  icons: { icon: { url: "/icon.png", type: "image/png", sizes: "32x32" } },
  openGraph: { siteName: "Sundew", type: "website", images: [OG_IMAGE] },
  twitter: { card: "summary_large_image", images: [OG_IMAGE] },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable}`}>
      <body>
        <header>
          <div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-6">
            <Link href="/" className="inline-flex items-center gap-2.5 text-lg font-medium tracking-[-0.01em] text-heading no-underline">
              <span aria-hidden="true" className="size-3.5 rounded-full bg-linear-135 from-grad-1 to-grad-3" />
              Sundew
            </Link>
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
