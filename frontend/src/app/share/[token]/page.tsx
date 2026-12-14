"use client";
import * as React from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Loader2, ShieldAlert } from "lucide-react";
import { Logo } from "@/components/brand/logo";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { useAuth } from "@/components/auth/auth-provider";
import { useErrorText } from "@/components/finance/ui";
import { api } from "@/lib/api";
import { useP5 } from "@/messages/p5";

/** Share link landing: the token is exchanged server-side (org + licence + expiry + revocation checks), then the
 *  financier is sent to the profile by grant id so the token does not stay in the address bar or history. */
export default function ShareLinkPage() {
  const { token } = useParams<{ token: string }>();
  const { t } = useP5();
  const { user, status } = useAuth();
  const router = useRouter();
  const errText = useErrorText();
  const [error, setError] = React.useState<unknown>(null);
  const started = React.useRef(false);

  React.useEffect(() => {
    if (status !== "authenticated" || user?.role !== "financier" || started.current) return;
    started.current = true;
    api<{ grant_id: string }>("/financier/open", { method: "POST", body: { token } })
      .then((r) => router.replace(`/financier/profiles/${r.grant_id}`))
      .catch(setError);
  }, [status, user, token, router]);

  let body: React.ReactNode;
  if (status === "loading" || (status === "authenticated" && user?.role === "financier" && !error)) {
    body = <p className="flex items-center gap-2 text-sm text-muted"><Loader2 className="size-4 animate-spin" />{t.shareLink.opening}</p>;
  } else if (status === "anonymous") {
    body = (
      <>
        <p className="text-sm text-muted">{t.shareLink.needLogin}</p>
        <Button asChild><Link href={`/login?next=${encodeURIComponent(`/share/${token}`)}`}>{t.shareLink.login}</Link></Button>
      </>
    );
  } else if (user && user.role !== "financier") {
    body = <Alert variant="warning">{t.shareLink.wrongRole}</Alert>;
  } else {
    body = <Alert variant="danger" title={t.shareLink.failed} data-testid="share-link-error">{errText(error)}</Alert>;
  }
  return (
    <main className="grid min-h-dvh place-items-center px-4">
      <Card className="w-full max-w-md">
        <CardContent className="space-y-4 p-8">
          <Logo />
          <h1 className="flex items-center gap-2 font-display text-lg font-bold text-brand"><ShieldAlert className="size-5 text-primary" />{t.shareLink.title}</h1>
          {body}
        </CardContent>
      </Card>
    </main>
  );
}
