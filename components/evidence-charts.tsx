"use client";

import { area, curveMonotoneX, line, scaleLinear } from "d3";
import { sankey, sankeyLinkHorizontal } from "d3-sankey";
import { KeyboardEvent, useMemo, useState } from "react";
import { useForecast } from "./forecast-provider";

type ForecastPoint = { date: string; p05_revenue: number; p50_revenue: number; p95_revenue: number };
type Allocation = { channel: string; baseline_budget: number; recommended_budget: number; change: number };

function money(value: number, currency: string) {
  return new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 0 }).format(value);
}

function shortDate(value: string) {
  return new Date(`${value}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function ForecastFanChart({ series, currency }: { series: ForecastPoint[]; currency: string }) {
  const [selectedIndex, setSelectedIndex] = useState(0);
  const chart = useMemo(() => {
    const width = 760;
    const height = 246;
    const margin = { top: 18, right: 20, bottom: 34, left: 56 };
    const max = Math.max(...series.map((point) => point.p95_revenue), 1);
    const x = scaleLinear().domain([0, Math.max(series.length - 1, 1)]).range([margin.left, width - margin.right]);
    const y = scaleLinear().domain([0, max * 1.08]).range([height - margin.bottom, margin.top]);
    const band = area<ForecastPoint>().x((_, index) => x(index)).y0((point) => y(point.p05_revenue)).y1((point) => y(point.p95_revenue)).curve(curveMonotoneX)(series) || "";
    const median = line<ForecastPoint>().x((_, index) => x(index)).y((point) => y(point.p50_revenue)).curve(curveMonotoneX)(series) || "";
    return { width, height, margin, x, y, max, band, median };
  }, [series]);
  const selected = series[selectedIndex];
  const choose = (index: number) => setSelectedIndex(index);
  const onKey = (event: KeyboardEvent<SVGGElement>, index: number) => {
    if (event.key === "ArrowRight") { event.preventDefault(); choose(Math.min(series.length - 1, index + 1)); }
    if (event.key === "ArrowLeft") { event.preventDefault(); choose(Math.max(0, index - 1)); }
  };

  if (!series.length) return null;
  return <div className="evidence-chart" aria-label="Interactive forecast uncertainty chart">
    <svg viewBox={`0 0 ${chart.width} ${chart.height}`} role="img" aria-labelledby="forecast-fan-title forecast-fan-desc">
      <title id="forecast-fan-title">Forecast median with 5th to 95th percentile uncertainty band</title>
      <desc id="forecast-fan-desc">Use the focusable forecast points to inspect each stored daily percentile range.</desc>
      {[0.25, 0.5, 0.75, 1].map((ratio) => <g key={ratio}><line className="evidence-gridline" x1={chart.margin.left} x2={chart.width - chart.margin.right} y1={chart.y(chart.max * ratio)} y2={chart.y(chart.max * ratio)} /><text className="evidence-axis" x={6} y={chart.y(chart.max * ratio) + 4}>{money(chart.max * ratio, currency)}</text></g>)}
      <path className="forecast-fan-band" d={chart.band} />
      <path className="forecast-fan-line" d={chart.median} />
      {series.map((point, index) => <g key={point.date} className="forecast-fan-point" role="button" tabIndex={0} aria-label={`${shortDate(point.date)}: median ${money(point.p50_revenue, currency)}, range ${money(point.p05_revenue, currency)} to ${money(point.p95_revenue, currency)}`} onClick={() => choose(index)} onFocus={() => choose(index)} onKeyDown={(event) => onKey(event, index)}>
        <circle cx={chart.x(index)} cy={chart.y(point.p50_revenue)} r={selectedIndex === index ? 7 : 4} />
      </g>)}
      {series.filter((_, index) => index % Math.max(1, Math.ceil(series.length / 5)) === 0 || index === series.length - 1).map((point, index) => {
        const actualIndex = series.indexOf(point);
        return <text className="evidence-axis evidence-axis-x" key={`${point.date}-${index}`} x={chart.x(actualIndex)} y={chart.height - 10}>{shortDate(point.date)}</text>;
      })}
    </svg>
    <div className="chart-tooltip" role="status" aria-live="polite"><span>{shortDate(selected.date)}</span><b>{money(selected.p50_revenue, currency)} median</b><small>p05–p95: {money(selected.p05_revenue, currency)} – {money(selected.p95_revenue, currency)}</small></div>
  </div>;
}

type FlowNode = { id: string; name: string; color: string };
type FlowLink = { source: string; target: string; value: number; channel: string };

export function AllocationFlowChart({ allocation, currency }: { allocation: Allocation[]; currency: string }) {
  const { announce } = useForecast();
  const [selected, setSelected] = useState<string | null>(allocation[0]?.channel || null);
  const graph = useMemo(() => {
    const nodes: FlowNode[] = [{ id: "baseline", name: "Baseline", color: "#8d88a3" }, { id: "recommended", name: "Recommended", color: "#b8e77a" }, ...allocation.flatMap((item) => [{ id: `from-${item.channel}`, name: item.channel, color: "#a482ff" }, { id: `to-${item.channel}`, name: item.channel, color: item.change >= 0 ? "#b8e77a" : "#efbe70" }])];
    const links: FlowLink[] = allocation.flatMap((item) => [{ source: "baseline", target: `from-${item.channel}`, value: Math.max(item.baseline_budget, 1), channel: item.channel }, { source: `to-${item.channel}`, target: "recommended", value: Math.max(item.recommended_budget, 1), channel: item.channel }]);
    const layout = sankey<FlowNode, FlowLink>().nodeId((node) => node.id).nodeWidth(14).nodePadding(12).extent([[20, 14], [700, 230]]);
    return layout({ nodes, links });
  }, [allocation]);
  if (!allocation.length) return null;
  const select = (channel: string) => { setSelected(channel); const item = allocation.find((candidate) => candidate.channel === channel); if (item) announce(`${item.channel}: ${item.change >= 0 ? "increase" : "decrease"} of ${money(Math.abs(item.change), currency)} versus its stored baseline.`); };
  return <div className="allocation-flow" aria-label="Interactive baseline to recommended allocation flow">
    <svg viewBox="0 0 720 252" role="img" aria-labelledby="allocation-flow-title allocation-flow-desc"><title id="allocation-flow-title">Baseline and recommended channel allocation flow</title><desc id="allocation-flow-desc">Select a channel flow to inspect the stored budget difference.</desc>
      {graph.links.map((link, index) => <path key={`${link.channel}-${index}`} className={`allocation-flow-link ${selected === link.channel ? "selected" : ""}`} d={sankeyLinkHorizontal()(link) || ""} onClick={() => select(link.channel)} role="button" tabIndex={0} aria-label={`Inspect ${link.channel} allocation`} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); select(link.channel); } }} />)}
      {graph.nodes.filter((node) => node.x0 !== undefined).map((node) => <g key={node.id}><rect x={node.x0} y={node.y0} width={(node.x1 || 0) - (node.x0 || 0)} height={(node.y1 || 0) - (node.y0 || 0)} fill={node.color} rx="4" /><text className="allocation-flow-label" x={(node.x0 || 0) < 100 ? (node.x1 || 0) + 6 : (node.x0 || 0) - 6} y={((node.y0 || 0) + (node.y1 || 0)) / 2 + 4} textAnchor={(node.x0 || 0) < 100 ? "start" : "end"}>{node.name}</text></g>)}
    </svg>
    <div className="chart-tooltip" role="status" aria-live="polite">{selected && (() => { const item = allocation.find((candidate) => candidate.channel === selected); return item ? <><span>{item.channel}</span><b>{money(item.recommended_budget, currency)} recommended</b><small>{item.change >= 0 ? "+" : "−"}{money(Math.abs(item.change), currency)} vs baseline</small></> : null; })()}</div>
  </div>;
}

export function ShareStateButton({ state, label = "Copy link" }: { state: Record<string, string | undefined>; label?: string }) {
  const { announce } = useForecast();
  async function copy() {
    const url = new URL(window.location.href);
    Object.entries(state).forEach(([key, value]) => value ? url.searchParams.set(key, value) : url.searchParams.delete(key));
    try { await navigator.clipboard.writeText(url.toString()); announce("A link to this exact workspace view was copied."); }
    catch { announce("Your browser blocked clipboard access. Copy the address bar to share this view."); }
  }
  return <button className="text-button share-button" type="button" onClick={() => void copy()}>{label}</button>;
}
