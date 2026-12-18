"use client";
import { readCookie } from "@/lib/utils";

export type ApiErrorBody = { code: string; message_ar: string; message_en: string; details?: unknown };

export class ApiError extends Error {
  constructor(public status: number, public body: ApiErrorBody) {
    super(body.message_en);
  }
  message_for(locale: "ar" | "en") {
    return locale === "ar" ? this.body.message_ar : this.body.message_en;
  }
}

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const NO_REFRESH = ["/auth/login", "/auth/register", "/auth/refresh", "/auth/logout", "/auth/csrf"];
let refreshing: Promise<boolean> | null = null;

export async function ensureCsrf(): Promise<string> {
  let tok = readCookie("dafter_csrf");
  if (!tok) {
    await fetch("/api/v1/auth/csrf", { credentials: "same-origin" });
    tok = readCookie("dafter_csrf");
  }
  return tok ?? "";
}

/** Single-flight refresh: concurrent 401s share one /auth/refresh call. */
export function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = (async () => {
      for (let attempt = 0; attempt < 2; attempt++) {
        const res = await fetch("/api/v1/auth/refresh", {
          method: "POST", credentials: "same-origin", headers: { "x-csrf-token": await ensureCsrf() },
        });
        if (res.ok) return true;
        if (res.status !== 409) return false; // 409 = another tab is refreshing; wait and retry once
        await new Promise((r) => setTimeout(r, 600));
      }
      return false;
    })().finally(() => setTimeout(() => (refreshing = null), 0));
  }
  return refreshing;
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}, retry = true): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = { accept: "application/json" };
  if (init.body !== undefined) headers["content-type"] = "application/json";
  if (UNSAFE.has(method)) headers["x-csrf-token"] = await ensureCsrf();
  const res = await fetch(`/api/v1${path}`, {
    method, headers, credentials: "same-origin",
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
  });
  if (res.status === 401 && retry && !NO_REFRESH.some((p) => path.startsWith(p))) {
    if (await refreshSession()) return api<T>(path, init, false);
  }
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    throw new ApiError(res.status, data?.error ?? {
      code: "network_error", message_ar: "تعذّر الاتصال بالخادم", message_en: "Could not reach the server",
    });
  }
  return data as T;
}

// ---- API types (mirror backend/app/*/schemas.py) ----
export type Membership = { business_id: string; name: string; member_role: string; onboarding_completed: boolean; is_demo: boolean };
export type Me = {
  id: string; full_name: string; email: string | null; phone: string | null;
  role: "owner" | "financier" | "econ_analyst" | "admin" | "support"; locale: "ar" | "en"; is_demo: boolean;
  businesses: Membership[];
};
export type FixedExpense = { label: string; monthly_baisa: number; monthly_amount: string };
export type Business = {
  id: string; name: string; category: string; wilayat: string; governorate: string; currency: string;
  is_demo: boolean; my_role: string; onboarding_completed_at: string | null; created_at: string;
  profile: null | {
    products_description: string; recording_method: string; has_fixed_expenses: boolean;
    fixed_expenses: FixedExpense[]; fixed_expenses_total_baisa: number; fixed_expenses_total: string;
    payment_methods: string[]; aggregate_consent: boolean;
  };
  logo_version: string | null;
};

/** Authenticated file download (CSV/Excel/PDF). Saves via a temporary object URL. */
export async function apiDownload(path: string, fallbackName: string, retry = true): Promise<void> {
  const res = await fetch(`/api/v1${path}`, { credentials: "same-origin" });
  if (res.status === 401 && retry && (await refreshSession())) return apiDownload(path, fallbackName, false);
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(res.status, data?.error ?? { code: "download_failed", message_ar: "تعذّر تنزيل الملف", message_en: "Download failed" });
  }
  const blob = await res.blob();
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Multipart upload with CSRF header. */
export async function apiUpload<T>(path: string, file: File, retry = true, method: "POST" | "PUT" = "POST"): Promise<T> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(`/api/v1${path}`, {
    method, body: fd, credentials: "same-origin", headers: { "x-csrf-token": await ensureCsrf() },
  });
  if (res.status === 401 && retry && (await refreshSession())) return apiUpload<T>(path, file, false, method);
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.error ?? { code: "upload_failed", message_ar: "تعذّر رفع الملف", message_en: "Upload failed" });
  return data as T;
}
