"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Field, PasswordInput } from "@/components/ui/field";
import { Alert } from "@/components/ui/alert";
import { api, ApiError, type Me } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { homeFor, useAuth } from "@/components/auth/auth-provider";

const OM_PHONE = /^(?:\+?968)?[79]\d{7}$/;

export default function RegisterPage() {
  const { m, locale } = useI18n();
  const { user, setUser } = useAuth();
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const e = m.auth.errors;
  const schema = z.object({
    full_name: z.string().trim().min(2, e.nameMin).max(120),
    email: z.string().trim().email(e.emailInvalid),
    phone: z.string().trim().optional().refine((v) => !v || OM_PHONE.test(v.replace(/[\s-]/g, "")), e.phoneInvalid),
    password: z.string().min(10, e.passwordMin).max(128),
    accept_terms: z.literal(true, { message: e.mustAccept }),
    accept_privacy: z.literal(true, { message: e.mustAccept }),
  });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Values>({ resolver: zodResolver(schema) });

  useEffect(() => { if (user) router.replace(homeFor(user)); }, [user, router]);

  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    try {
      const me = await api<Me>("/auth/register", { method: "POST", body: { ...v, phone: v.phone || null, locale } });
      setUser(me);
      router.replace("/onboarding");
    } catch (err) {
      setError(err instanceof ApiError ? err.message_for(locale) : m.common.unknownError);
    }
  });

  return (
    <div className="animate-fade-up">
      <h1 className="text-2xl font-bold text-brand md:text-3xl">{m.auth.registerTitle}</h1>
      <p className="mt-2 text-muted">{m.auth.registerSub}</p>
      <form onSubmit={onSubmit} noValidate className="mt-8 space-y-4">
        {error && <Alert variant="danger">{error}</Alert>}
        <Field id="full_name" label={m.auth.fullName} error={errors.full_name?.message}>
          <Input id="full_name" autoComplete="name" aria-invalid={!!errors.full_name} {...register("full_name")} />
        </Field>
        <Field id="email" label={m.auth.email} error={errors.email?.message}>
          <Input id="email" type="email" autoComplete="email" dir="ltr" className="text-start" aria-invalid={!!errors.email} {...register("email")} />
        </Field>
        <Field id="phone" label={m.auth.phone} hint={m.auth.phoneHint} error={errors.phone?.message}>
          <Input id="phone" type="tel" inputMode="tel" autoComplete="tel" dir="ltr" className="text-start" aria-invalid={!!errors.phone} {...register("phone")} />
        </Field>
        <Field id="password" label={m.auth.password} hint={m.auth.passwordHint} error={errors.password?.message}>
          <PasswordInput id="password" autoComplete="new-password" showLabel={m.auth.showPassword} hideLabel={m.auth.hidePassword}
            aria-invalid={!!errors.password} {...register("password")} />
        </Field>
        <fieldset className="space-y-2 pt-1">
          {(["accept_terms", "accept_privacy"] as const).map((k) => (
            <div key={k}>
              <label className="flex min-h-11 cursor-pointer items-start gap-3 text-sm">
                <input type="checkbox" className="mt-1 size-4 accent-[var(--primary)]" {...register(k)} />
                <span>{k === "accept_terms" ? m.auth.acceptTerms : m.auth.acceptPrivacy}</span>
              </label>
              {errors[k] && <p role="alert" className="ms-7 text-sm text-danger">{errors[k]?.message}</p>}
            </div>
          ))}
        </fieldset>
        <Button type="submit" size="lg" className="w-full" loading={isSubmitting}>{m.auth.register}</Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">
        {m.auth.haveAccount} <Link href="/login" className="font-semibold text-primary hover:underline">{m.auth.signIn}</Link>
      </p>
    </div>
  );
}
