"use client";
import { RequireAuth } from "@/components/auth/require-auth";
import { Sidebar } from "@/components/layout/sidebar";
import { Topbar } from "@/components/layout/topbar";
import { BottomNav } from "@/components/layout/bottom-nav";
import { useCurrentBusiness } from "@/lib/use-business";

function Shell({ children }: { children: React.ReactNode }) {
  const { membership, data: business } = useCurrentBusiness();
  return (
    <div className="min-h-dvh">
      <Sidebar business={business} />
      <div className="lg:ps-72">
        <Topbar title={membership?.name} isDemo={membership?.is_demo} settingsHref="/app/settings" business={business} />
        <main className="mx-auto max-w-6xl px-4 pb-28 pt-6 md:px-8 lg:pb-12">{children}</main>
      </div>
      <BottomNav />
    </div>
  );
}

export default function OwnerLayout({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth roles={["owner"]} requireBusiness>
      <Shell>{children}</Shell>
    </RequireAuth>
  );
}
