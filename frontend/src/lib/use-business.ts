"use client";
import { useQuery } from "@tanstack/react-query";
import { api, type Business } from "@/lib/api";
import { useAuth } from "@/components/auth/auth-provider";

export function useCurrentBusiness() {
  const { user } = useAuth();
  const membership = user?.businesses.find((b) => b.onboarding_completed);
  const q = useQuery({
    queryKey: ["business", membership?.business_id],
    queryFn: () => api<Business>(`/businesses/${membership!.business_id}`),
    enabled: !!membership,
  });
  return { membership, ...q };
}
