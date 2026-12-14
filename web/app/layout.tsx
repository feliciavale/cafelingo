import type { Metadata } from "next";
import { Geist, Sniglet } from "next/font/google";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

// Same font as the logo
const sniglet = Sniglet({
  variable: "--font-sniglet",
  weight: "800",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Cafélingo",
  description: "Find cafes near you in Jabodetabek",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geistSans.variable} ${sniglet.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
