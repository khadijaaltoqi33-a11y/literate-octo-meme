"use client";
import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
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

function safeNext(next: string | null): string | null {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : null;
}

function LoginForm() {
  const { m, locale } = useI18n();
  const { user, setUser } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [error, setError] = useState<string | null>(null);
  const schema = z.object({
    identifier: z.string().trim().min(3, m.auth.errors.identifierRequired),
    password: z.string().min(1, m.auth.errors.passwordRequired),
  });
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });

  useEffect(() => { if (user) router.replace(safeNext(params.get("next")) ?? homeFor(user)); }, [user, router, params]);

  const onSubmit = handleSubmit(async (values) => {
    setError(null);
    try {
      const me = await api<Me>("/auth/login", { method: "POST", body: values });
      setUser(me);
      router.replace(safeNext(params.get("next")) ?? homeFor(me));
    } catch (e) {
      setError(e instanceof ApiError ? e.message_for(locale) : m.common.unknownError);
    }
  });

  return (
    <div className="animate-fade-up">
      <h1 className="text-2xl font-bold text-brand md:text-3xl">{m.auth.loginTitle}</h1>
      <p className="mt-2 text-muted">{m.auth.loginSub}</p>
      <form onSubmit={onSubmit} noValidate className="mt-8 space-y-5" aria-describedby={error ? "login-error" : undefined}>
        {error && <Alert variant="danger" id="login-error">{error}</Alert>}
        <Field id="identifier" label={m.auth.identifier} error={errors.identifier?.message}>
          <Input id="identifier" autoComplete="username" dir="ltr" className="text-start" aria-invalid={!!errors.identifier} {...register("identifier")} />
        </Field>
        <Field id="password" label={m.auth.password} error={errors.password?.message}>
          <PasswordInput id="password" autoComplete="current-password" showLabel={m.auth.showPassword} hideLabel={m.auth.hidePassword}
            aria-invalid={!!errors.password} {...register("password")} />
        </Field>
        <Button type="submit" size="lg" className="w-full" loading={isSubmitting}>{m.auth.login}</Button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">
        {m.auth.noAccount} <Link href="/register" className="font-semibold text-primary hover:underline">{m.auth.createOne}</Link>
      </p>
      <p className="mt-8 text-center text-xs text-muted/80" dir="auto">{m.auth.demoHint}</p>
      <p className="mt-2 text-center text-xs"><Link href="/demo" className="text-primary hover:underline" data-testid="login-demo-link">{m.auth.demoTour}</Link></p>
    </div>
  );
}

export default function LoginPage() {
  return <Suspense><LoginForm /></Suspense>;
}
