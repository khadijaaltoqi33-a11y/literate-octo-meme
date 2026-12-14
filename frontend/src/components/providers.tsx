"use client";
import { useState } from "react";
import { ThemeProvider } from "next-themes";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import { I18nProvider, type Locale } from "@/lib/i18n";
import { AuthProvider } from "@/components/auth/auth-provider";
import { DemoTour } from "@/components/demo/tour";

export function Providers({ locale, children }: { locale: Locale; children: React.ReactNode }) {
  const [qc] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } }));
  return (
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem disableTransitionOnChange>
      <I18nProvider initialLocale={locale}>
        <QueryClientProvider client={qc}>
          <AuthProvider>
            {children}
            <DemoTour />
            <Toaster position="top-center" richColors dir={locale === "ar" ? "rtl" : "ltr"} toastOptions={{ style: { fontFamily: "var(--font-sans)" } }} />
          </AuthProvider>
        </QueryClientProvider>
      </I18nProvider>
    </ThemeProvider>
  );
}
