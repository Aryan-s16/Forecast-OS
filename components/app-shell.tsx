"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useRef, useState } from "react";
import { money, useForecast } from "./forecast-provider";

const navigation = [
  ["Overview", "/dashboard", "◫"], ["Forecast Studio", "/forecast-studio", "▱"], ["Budget Optimization", "/budget-simulator", "◌"], ["Scenario Lab", "/scenario-lab", "◫"], ["Risk Center", "/risk-center", "◇"], ["Insights", "/insights", "✦"], ["Reports", "/reports", "▱"],
];
const pageLabels: Record<string, string> = {
  "/dashboard": "Overview",
  "/forecast-studio": "Forecast Studio",
  "/budget-simulator": "Budget Optimization",
  "/scenario-lab": "Scenario Lab",
  "/risk-center": "Risk Center",
  "/insights": "Insights",
  "/reports": "Reports",
  "/settings": "Settings",
  "/data-sources": "Data sources",
};

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { theme, setTheme, values, notice, clearNotice, announce } = useForecast();
  const [boardOpen, setBoardOpen] = useState(false);
  const closeBoardRef = useRef<HTMLButtonElement>(null);
  const pageName = pageLabels[pathname] ?? "Workspace";
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && boardOpen) { setBoardOpen(false); return; }
      const target = event.target as HTMLElement | null;
      if (!(event.metaKey || event.ctrlKey) || target?.matches("input, textarea, select, [contenteditable=true]")) return;
      const index = Number(event.key) - 1;
      if (index < 0 || index >= navigation.length) return;
      event.preventDefault();
      router.push(navigation[index][1]);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [boardOpen, router]);
  useEffect(() => { if (boardOpen) closeBoardRef.current?.focus(); }, [boardOpen]);
  return <div className={`app-shell ${theme === "light" ? "light-mode" : ""}`}>
    <a className="skip-link" href="#main-content">Skip to workspace content</a>
    <aside className="sidebar">
      <Link href="/dashboard" className="brand"><span className="brand-mark">f</span><span>forecast<span>OS</span></span></Link>
      <div className="workspace-switch"><span className="workspace-dot" /> Northstar Commerce <span className="chevron">⌄</span></div>
      <nav aria-label="Primary navigation"><p className="nav-label">WORKSPACE</p>{navigation.map(([label, href, icon], index) => <Link key={href} href={href} aria-current={pathname === href ? "page" : undefined} className={`nav-item ${pathname === href ? "active" : ""}`}><span className="nav-icon">{icon}</span>{label}<kbd>⌘{index + 1}</kbd></Link>)}<p className="nav-label nav-spacer">MANAGE</p><Link aria-current={pathname === "/data-sources" ? "page" : undefined} className={`nav-item ${pathname === "/data-sources" ? "active" : ""}`} href="/data-sources"><span className="nav-icon">◌</span>Data sources <span className="pill-count">5</span></Link><Link aria-current={pathname === "/settings" ? "page" : undefined} className={`nav-item ${pathname === "/settings" ? "active" : ""}`} href="/settings"><span className="nav-icon">⊙</span>Settings</Link></nav>
      <div className="sidebar-bottom"><div className="usage"><div><span>Forecast credits</span><strong>842 / 1,000</strong></div><div className="usage-track"><span /></div></div><div className="profile"><span className="avatar">AM</span><div><strong>Aditi Mehta</strong><small>Admin · Northstar</small></div><button aria-label="Profile menu" onClick={() => announce("Profile and organization controls are introduced with Phase 10 access management.")}>···</button></div></div>
    </aside>
    <section className="content"><header className="topbar"><div className="crumbs"><span>Workspace</span><i>/</i><b>{pageName}</b><span className="live-dot">Demo workspace</span></div><div className="top-actions"><button className="icon-button" aria-label="Search workspace" onClick={() => announce("Search becomes available when workspace records are stored in Phase 2.")}>⌕</button><button className="icon-button" aria-label="Notifications" onClick={() => announce("There are no persisted notifications in the local Phase 1 workspace.")}>◔<em /></button><span className="date-button">Jun 01 – Jun 30, 2026</span><button className="board-button" onClick={() => setBoardOpen(true)}>✦ Board view</button></div></header><main id="main-content" className="page-scroll" tabIndex={-1}>{children}</main></section>
    {notice && <div className="toast" role="status"><span>✓</span>{notice}<button onClick={clearNotice} aria-label="Dismiss notice">×</button></div>}
    {boardOpen && <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="board-view-title"><div className="modal"><button ref={closeBoardRef} className="close" onClick={() => setBoardOpen(false)} aria-label="Close board view">×</button><span className="modal-spark">✦</span><p className="eyebrow">JUNE BOARD BRIEF</p><h2 id="board-view-title">Revenue is tracking ahead of plan.</h2><p>ForecastOS expects {money(values.revenue)} in revenue at {values.confidence}% confidence. The clearest growth lever is a ₹42K shift into Google Shopping.</p><div className="board-grid"><div><span>Revenue outlook</span><b>+14.2%</b></div><div><span>Risk level</span><b className="positive">Low</b></div><div><span>Recommended move</span><b>Scale Shopping</b></div></div><button className="primary-wide" onClick={() => setBoardOpen(false)}>Back to workspace</button></div></div>}
    <button className="theme-toggle" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="Toggle theme">{theme === "dark" ? "☼" : "◐"}</button>
  </div>;
}
