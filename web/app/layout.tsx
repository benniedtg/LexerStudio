import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { Sidebar } from "@/components/Sidebar";
import { RESTORE_SIDEBAR } from "@/lib/sidebar";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "Lexer Studio",
  description: "Upload documents and inspect parsed blocks against the source page.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // The script below sets data-sidebar before React takes over, so <html> differs from what the server sent.
    <html lang="en" suppressHydrationWarning className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <head>
        <script dangerouslySetInnerHTML={{ __html: RESTORE_SIDEBAR }} />
      </head>
      <body className="flex h-full flex-col bg-surface text-ink md:flex-row">
        <Sidebar />
        <div className="min-h-0 min-w-0 flex-1">{children}</div>
      </body>
    </html>
  );
}
