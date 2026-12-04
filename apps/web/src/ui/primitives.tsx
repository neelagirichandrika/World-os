import { AlertTriangle, Info, Loader2, PlugZap, type LucideIcon } from "lucide-react";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { ApiError } from "../api/client";

export function Spinner() {
  return <span className="spinner" role="status" aria-label="Loading" />;
}

export function Logo({ size = 22 }: { size?: number }) {
  const ticks = Array.from({ length: 24 }, (_, i) => (i * 360) / 24);
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" fill="none" aria-hidden="true">
      <circle cx="20" cy="20" r="18.5" fill="#f8f2e6" stroke="#2b221a" strokeWidth="1.6" />
      <circle cx="20" cy="20" r="14" stroke="#2b221a" strokeWidth="0.9" />
      {ticks.map((deg) => (
        <line
          key={deg}
          x1="20"
          y1="3.6"
          x2="20"
          y2="5.4"
          stroke="#2b221a"
          strokeWidth="0.9"
          transform={`rotate(${deg} 20 20)`}
        />
      ))}
      <path
        d="M20 10.5 28.2 15.2v9.6L20 29.5l-8.2-4.7v-9.6L20 10.5Z"
        fill="#ec4f97"
        stroke="#2b221a"
        strokeWidth="1.3"
      />
      <path d="M11.8 15.2 20 20l8.2-4.8M20 20v9.5" stroke="#2b221a" strokeWidth="1.1" />
    </svg>
  );
}

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: LucideIcon;
  label: string;
  pressed?: boolean;
}

/** Icon-only button. `label` is required: it is the accessible name and the tooltip. */
export function IconButton({ icon: Icon, label, pressed, ...rest }: IconButtonProps) {
  return (
    <button
      type="button"
      className="icon-btn"
      aria-label={label}
      title={label}
      aria-pressed={pressed}
      {...rest}
    >
      <Icon size={16} strokeWidth={1.8} />
    </button>
  );
}

export function Button({
  icon: Icon,
  variant,
  small,
  children,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  icon?: LucideIcon;
  variant?: "primary" | "ghost";
  small?: boolean;
}) {
  return (
    <button
      type="button"
      className={`btn ${variant ?? ""} ${small ? "small" : ""}`.trim()}
      {...rest}
    >
      {Icon && <Icon size={small ? 13 : 15} strokeWidth={1.9} />}
      {children}
    </button>
  );
}

export function Badge({
  tone,
  children,
  title,
}: {
  tone?: "ok" | "warn" | "err" | "accent" | "violet";
  children: ReactNode;
  title?: string;
}) {
  return (
    <span className={`badge ${tone ?? ""}`.trim()} title={title}>
      {children}
    </span>
  );
}

export function Empty({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <Icon size={26} strokeWidth={1.5} />
      <div className="title">{title}</div>
      {children && <div style={{ maxWidth: 340 }}>{children}</div>}
    </div>
  );
}

export function Loading({ label }: { label: string }) {
  return (
    <div className="empty">
      <Spinner />
      <div>{label}</div>
    </div>
  );
}

/** Renders any thrown value, showing Problem details (code, request id) when the API sent them. */
export function ErrorNotice({ error, title }: { error: unknown; title?: string }) {
  const api = error instanceof ApiError ? error : null;
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div className="notice err" role="alert">
      <AlertTriangle size={16} />
      <div>
        <div className="title">
          {title ?? (api?.isNetwork ? "Backend unreachable" : "Request failed")}
        </div>
        <div>{message}</div>
        {api && !api.isNetwork && (
          <div className="meta mono">
            {api.status} {api.code}
            {api.requestId ? ` · request ${api.requestId}` : ""}
          </div>
        )}
        {api?.problem?.errors?.length ? (
          <ul style={{ margin: "6px 0 0", paddingLeft: 16 }}>
            {api.problem.errors.map((e, i) => (
              <li key={i}>
                <span className="mono">{e.field}</span>: {e.message}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </div>
  );
}

/** Shown where a backend capability is missing. Names the exact dependency. */
export function Unavailable({
  feature,
  endpoint,
  children,
}: {
  feature: string;
  endpoint: string;
  children?: ReactNode;
}) {
  return (
    <div className="notice warn" role="status">
      <PlugZap size={16} />
      <div>
        <div className="title">{feature} is not available yet</div>
        <div>{children}</div>
        <div className="meta mono">Backend dependency: {endpoint}</div>
      </div>
    </div>
  );
}

export function InfoNotice({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="notice info">
      <Info size={16} />
      <div>
        <div className="title">{title}</div>
        {children && <div className="dim">{children}</div>}
      </div>
    </div>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  );
}

export function Pending({ label }: { label: string }) {
  return (
    <span className="row dim">
      <Loader2
        size={14}
        className="spinner-icon"
        style={{ animation: "spin 0.8s linear infinite" }}
      />
      {label}
    </span>
  );
}
