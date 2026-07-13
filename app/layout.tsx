import type { Metadata } from "next";
import { headers } from "next/headers";
import { ForecastProvider } from "../components/forecast-provider";
import "./globals.css";
import "./foundation.css";
import "./phase9.css";
import "./phase10.css";
import "./typography.css";

export async function generateMetadata(): Promise<Metadata> {
  const requestHeaders = await headers();
  const host = requestHeaders.get("x-forwarded-host") || requestHeaders.get("host") || "localhost:3001";
  const protocol = requestHeaders.get("x-forwarded-proto") || "http";
  const title = "ForecastOS — Executive Marketing Decisions";
  const description = "Traceable marketing decision intelligence from data import through reviewed executive board artifacts.";
  return {
    metadataBase: new URL(`${protocol}://${host}`),
    title,
    description,
    icons: { icon: "/favicon.svg" },
    openGraph: { title, description, type: "website", images: [{ url: "/og.png", width: 1792, height: 896, alt: "ForecastOS evidence-led marketing decisions" }] },
    twitter: { card: "summary_large_image", title, description, images: ["/og.png"] },
  };
}

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body><ForecastProvider>{children}</ForecastProvider></body></html>;
}
