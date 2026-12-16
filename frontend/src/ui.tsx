import { type ComponentProps, type ReactNode } from "react";
import { Slot } from "@radix-ui/react-slot";
import * as Dialog from "@radix-ui/react-dialog";
import { cva, type VariantProps } from "class-variance-authority";
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import {
  AlertCircle,
  X,
  CheckCheck,
  Clock3,
  ArrowUpRight,
  Inbox,
} from "lucide-react";
import { human, type Status } from "./api";

const button = cva(
  "btn inline-flex items-center justify-center gap-2 font-semibold disabled:opacity-50",
  {
    variants: {
      variant: {
        primary: "primary",
        outline: "outline-btn",
        ghost: "ghost",
        warn: "warn",
      },
    },
    defaultVariants: { variant: "primary" },
  },
);
export function Button({
  variant,
  className,
  asChild = false,
  ...props
}: ComponentProps<"button"> &
  VariantProps<typeof button> & { asChild?: boolean }) {
  const Tag = asChild ? Slot : "button";
  return (
    <Tag className={twMerge(clsx(button({ variant }), className))} {...props} />
  );
}
export function Modal({
  title,
  description,
  close,
  children,
}: {
  title: string;
  description: string;
  close: () => void;
  children: ReactNode;
}) {
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="scrim" />
        <Dialog.Content className="modal card">
          <Dialog.Title className="pr-10">{title}</Dialog.Title>
          <Dialog.Close
            className="icon-button absolute top-5 right-5"
            aria-label="Close dialog"
          >
            <X />
          </Dialog.Close>
          <Dialog.Description className="muted mt-2 mb-6">
            {description}
          </Dialog.Description>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export function Logo() {
  return (
    <div className="brand">
      <svg width="36" height="36" viewBox="0 0 40 40" aria-hidden="true">
        <path
          fill="currentColor"
          d="M4 18a16 16 0 1 1 12 15.5L4 37l2.7-10A16 16 0 0 1 4 18"
        />
        <path
          d="M12 19h4l3-7 3 13 3-6h4"
          stroke="var(--logo-ink)"
          fill="none"
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      Support Intelligence
    </div>
  );
}
export function PageTitle({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle: string;
  action?: ReactNode;
}) {
  return (
    <header className="page-title">
      <div>
        <h1>{title}</h1>
        <p className="muted mt-1">{subtitle}</p>
      </div>
      {action}
    </header>
  );
}
export function Badge({ status }: { status: Status }) {
  const Icon = {
    open: Inbox,
    in_review: Clock3,
    resolved: CheckCheck,
    escalated: ArrowUpRight,
  }[status];
  return (
    <span className={"badge " + status}>
      <Icon size={14} />
      {human(status)}
    </span>
  );
}
export function Failure({
  error,
  retry,
}: {
  error: Error;
  retry?: () => void;
}) {
  return (
    <div className="failure" role="alert">
      <AlertCircle size={18} />
      <span>{error.message}</span>
      {retry && (
        <button type="button" className="text-link" onClick={retry}>
          Retry
        </button>
      )}
    </div>
  );
}
export function Loading() {
  return (
    <div role="status" className="loading">
      <span className="sr-only">Loading</span>
      {[1, 2, 3].map((n) => (
        <div key={n} className="skeleton" />
      ))}
    </div>
  );
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <div className="empty-icon">
        <Inbox size={30} />
      </div>
      <h2>{title}</h2>
      <div className="muted max-w-sm mt-2">{children}</div>
    </div>
  );
}
