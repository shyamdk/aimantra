import type { Metadata } from "next";

import "./globals.css";

const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME ?? "AI Mantra";

export const metadata: Metadata = {
  title: { default: APP_NAME, template: `%s · ${APP_NAME}` },
  description: "Trending topics to researched, approved short videos.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="flex min-h-full bg-white text-zinc-900">{children}</body>
    </html>
  );
}
