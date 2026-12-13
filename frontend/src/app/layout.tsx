import type { Metadata, Viewport } from "next";
import "@fontsource/ibm-plex-sans-arabic/400.css";
import "@fontsource/ibm-plex-sans-arabic/500.css";
import "@fontsource/ibm-plex-sans-arabic/600.css";
import "@fontsource/alexandria/500.css";
import "@fontsource/alexandria/600.css";
import "@fontsource/alexandria/700.css";
import "./globals.css";
import { Providers } from "@/components/providers";
import { getServerLocale } from "@/lib/locale-server";

export const metadata: Metadata = {
  title: { default: "دَفْتَر AI | DAFTER AI", template: "%s · دَفْتَر AI" },
  description: "مشروعك يتكلم... ودفتر يفهم. وكيل مالي ذكي للمشاريع الصغيرة في عُمان.",
  applicationName: "DAFTER AI",
  appleWebApp: { capable: true, title: "دفتر AI", statusBarStyle: "default" },
};

export const viewport: Viewport = {
  themeColor: [{ media: "(prefers-color-scheme: light)", color: "#F8F7F2" }, { media: "(prefers-color-scheme: dark)", color: "#0F1A18" }],
  width: "device-width", initialScale: 1, viewportFit: "cover",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const locale = await getServerLocale();
  return (
    <html lang={locale} dir={locale === "ar" ? "rtl" : "ltr"} suppressHydrationWarning>
      <body className="min-h-dvh">
        <Providers locale={locale}>{children}</Providers>
      </body>
    </html>
  );
}
