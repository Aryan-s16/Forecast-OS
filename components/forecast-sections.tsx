"use client";

import { ReactNode } from "react";
import { money, Scenario, useForecast } from "./forecast-provider";
import { Card, SectionTitle, StatusBadge } from "./ui";

const chartPoints = [18, 24, 21, 33, 28, 39, 35, 48, 43, 54, 49, 62, 58, 70, 66, 79, 76, 88];
const channels = [{ name: "Google", tone: "indigo", value: 44, change: "+12.8%" }, { name: "Meta", tone: "violet", value: 32, change: "+8.4%" }, { name: "Microsoft", tone: "sky", value: 14, change: "+4.1%" }, { name: "Organic", tone: "emerald", value: 10, change: "+15.2%" }];

export function ForecastChart({ expanded = false }: { expanded?: boolean }) {
  const { values } = useForecast();
  return <Card className={`forecast-panel ${expanded ? "forecast-expanded" : ""}`}><SectionTitle eyebrow="REVENUE OUTLOOK" title="Forecast with confidence" trailing={<div className="chart-legend"><span><i className="legend-line" />Actual</span><span><i className="legend-dash" />Forecast</span></div>} /><div className="forecast-stat"><strong>{money(values.revenue)}</strong><span>Median projection</span><small>↑ ₹1.56L above baseline</small></div><div className="forecast-chart" aria-label="Revenue forecast chart"><div className="chart-gridlines" /><div className="confidence-area" /><div className="trend-line">{chartPoints.map((point, index) => index < chartPoints.length - 1 && <i key={index} style={{ left: `${index * 5.55}%`, bottom: `${point}%`, width: "7.3%", transform: `rotate(${Math.atan2(chartPoints[index + 1] - point, 10) * 4.7}deg)` }} />)}</div><div className="forecast-divider"><span>Today</span></div><div className="chart-y"><span>₹15L</span><span>₹10L</span><span>₹5L</span><span>0</span></div><div className="chart-x"><span>Jun 02</span><span>Jun 09</span><span>Jun 16</span><span>Jun 23</span><span>Jun 30</span><span>Jul 07</span></div></div><div className="prediction-note"><span className="ai-orb">✦</span><p><b>Dashboard demo visual</b> · Train and inspect a real, versioned model in Forecast Studio. Calibrated confidence intervals remain a later phase.</p></div></Card>;
}

export function ScenarioControl() {
  const { scenario, setScenario } = useForecast();
  return <div className="scenario-tabs" aria-label="Forecast scenario">{(["Expected", "Upside", "Downside"] as Scenario[]).map((item) => <button key={item} className={scenario === item ? "selected" : ""} onClick={() => setScenario(item)}>{item}</button>)}</div>;
}

export function LiveSimulator() {
  const { scenario, google, setGoogle, meta, setMeta, values } = useForecast();
  return <Card className="simulator"><SectionTitle eyebrow="LIVE SIMULATOR" title="Explore a future" trailing={<span className="live-label"><i /> Local state</span>} /><ScenarioControl /><label><span>Google Ads</span><b>{google}%</b><input aria-label="Google Ads allocation" type="range" min="25" max="65" value={google} onChange={(event) => setGoogle(Number(event.target.value))} /></label><label><span>Meta Ads</span><b>{meta}%</b><input aria-label="Meta Ads allocation" type="range" min="15" max="50" value={meta} onChange={(event) => setMeta(Number(event.target.value))} /></label><div className="sim-result"><div><span>Projected revenue</span><strong>{money(values.revenue)}</strong></div><div><span>Projected ROAS</span><strong>{values.roas}×</strong></div><div><span>Confidence</span><strong>{values.confidence}%</strong></div></div><p className="local-note">{scenario} scenario · Changes stay on this device until Phase 2 persistence.</p></Card>;
}

export function AllocationPanel() { return <Card className="allocation"><SectionTitle eyebrow="OPTIMIZATION" title="Recommended allocation" trailing={<StatusBadge>Demo plan</StatusBadge>} /><div className="allocation-total"><div><strong>₹2.88L</strong><span>Paid media budget</span></div><span className="positive">+₹38K incremental profit</span></div><div className="allocation-chart">{channels.map((channel) => <div className="channel" key={channel.name}><div className="channel-head"><span><i className={channel.tone} />{channel.name}</span><b>{channel.value}%</b></div><div className="channel-bar"><span className={channel.tone} style={{ width: `${channel.value * 1.8}%` }} /></div><small>{channel.change} predicted efficiency</small></div>)}</div><p className="local-note">A real constrained optimizer is planned for Phase 6.</p></Card>; }

export function PriorityPanel() { const priorities: Array<[string, string, string, string]> = [["↗", "Scale Shopping campaigns", "Shift ₹42K from Meta prospecting. Expected +₹1.12L revenue.", "High impact · High confidence"], ["⊙", "Watch Meta frequency", "Audience fatigue may reduce ROAS by 11% next week.", "Medium impact · 78% confidence"], ["✦", "Capture returning demand", "SMS + paid search overlap is creating an opportunity.", "High impact · 89% confidence"]]; return <Card className="actions-panel"><SectionTitle eyebrow="AI PRIORITIES" title="What to do next" trailing={<StatusBadge tone="warning">Dashboard baseline</StatusBadge>} />{priorities.map(([icon, title, description, evidence], index) => <div className={`priority ${index === 0 ? "high" : index === 1 ? "medium" : "neutral"}`} key={title}><span className="priority-icon">{icon}</span><div><b>{title}</b><p>{description}</p><small>{evidence}</small></div></div>)}<div className="copilot"><span>✦</span><div><b>Use the grounded intelligence workspace</b><small>Open Insights after Budget Optimization to create a cited, stored Phase 7 brief.</small></div></div></Card>; }

export function RiskPanel() { return <Card className="risks"><SectionTitle eyebrow="RISK INTELLIGENCE" title="Signals to watch" trailing={<span className="risk-score">24 <small>LOW</small></span>} /><div className="thermometer"><i /><i /><i /><i className="warm" /><i className="warm" /><i className="hot" /></div><p className="risk-caption">This is a demo signal view. Real risk scoring and anomaly detection arrive after the forecast engine.</p><RiskItem tone="amber" title="Meta frequency climbing" detail="Could soften creative response in 6 days" change="+12%" /><RiskItem tone="purple" title="Google CPC variance" detail="Volatility is above your 90-day baseline" change="+8%" /></Card>; }

function RiskItem({ tone, title, detail, change }: { tone: string; title: string; detail: string; change: string }) { return <div className="risk-item"><span className={`risk-dot ${tone}`} /><div><b>{title}</b><small>{detail}</small></div><span>{change}</span></div>; }

export function DataPoint({ label, value, detail }: { label: string; value: string; detail: string }) { return <div className="data-point"><span>{label}</span><strong>{value}</strong><small>{detail}</small></div>; }

export function FeatureList({ children }: { children: ReactNode }) { return <div className="feature-list">{children}</div>; }
