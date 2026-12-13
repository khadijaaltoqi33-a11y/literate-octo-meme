import * as React from "react";
import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const alertVariants = cva("flex gap-3 rounded-xl border p-4 text-sm leading-relaxed [&>svg]:mt-0.5 [&>svg]:size-5 [&>svg]:shrink-0", {
  variants: {
    variant: {
      info: "border-border bg-mint/60 text-foreground [&>svg]:text-primary",
      success: "border-success/30 bg-success-bg text-foreground [&>svg]:text-success",
      warning: "border-warning/30 bg-warning-bg text-foreground [&>svg]:text-warning",
      danger: "border-danger/30 bg-danger-bg text-foreground [&>svg]:text-danger",
    },
  },
  defaultVariants: { variant: "info" },
});
const ICONS = { info: Info, success: CheckCircle2, warning: AlertTriangle, danger: XCircle };

export function Alert({ className, variant = "info", title, children, ...props }:
  Omit<React.HTMLAttributes<HTMLDivElement>, "title"> & VariantProps<typeof alertVariants> & { title?: React.ReactNode }) {
  const Icon = ICONS[variant ?? "info"];
  return (
    <div role={variant === "danger" ? "alert" : "status"} className={cn(alertVariants({ variant }), className)} {...props}>
      <Icon aria-hidden />
      <div className="space-y-0.5">
        {title && <p className="font-display font-semibold">{title}</p>}
        <div>{children}</div>
      </div>
    </div>
  );
}
