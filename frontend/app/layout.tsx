import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Voice2KSEB · Admin Console",
  description:
    "Administration console for the Voice2KSEB bilingual voice agent (demo project, not affiliated with KSEB).",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen">{children}</body>
    </html>
  );
}
