import { ReactNode } from "react";

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) { return <section className={`panel ${className}`}>{children}</section>; }
export function PageHeading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: ReactNode }) {
  return <section className="page-heading"><div><p className="eyebrow">{eyebrow}</p><h1>{title}</h1><p>{description}</p></div>{action}</section>;
}
export function Metric({ label, value, detail, tone = "default" }: { label: string; value: string; detail: string; tone?: "default" | "positive" | "warning" }) {
  return <article className={`metric-card ${tone}`}><span>{label}</span><strong>{value}</strong><small>{detail}</small></article>;
}
export function SectionTitle({ eyebrow, title, trailing }: { eyebrow: string; title: string; trailing?: ReactNode }) {
  return <div className="panel-heading"><div><p className="panel-kicker">{eyebrow}</p><h2>{title}</h2></div>{trailing}</div>;
}
export function StatusBadge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "positive" | "warning" }) { return <span className={`status-badge ${tone}`}>{children}</span>; }
