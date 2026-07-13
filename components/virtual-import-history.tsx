"use client";

import { UIEvent, useMemo, useState } from "react";
import { StatusBadge } from "./ui";

type ImportSource = {
  id: string;
  source_name: string;
  provider: string;
  status: string;
  byte_size: number;
  raw_sha256: string;
  accepted_rows: number;
  data_quality_score: number | null;
};

const rowHeight = 68;
const viewportHeight = 408;

function formatBytes(bytes: number) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function sourceTone(source: ImportSource): "positive" | "warning" | "neutral" {
  if (source.status === "completed") return "positive";
  if (source.status === "completed_with_findings" || source.status === "failed") return "warning";
  return "neutral";
}

function sourceLabel(source: ImportSource) {
  return source.status === "completed_with_findings" ? "Review findings" : source.status.replaceAll("_", " ");
}

export function VirtualImportHistory({ sources, onReview }: { sources: ImportSource[]; onReview: (sourceId: string) => void }) {
  const [scrollTop, setScrollTop] = useState(0);
  const { start, visible } = useMemo(() => {
    const startIndex = Math.max(0, Math.floor(scrollTop / rowHeight) - 3);
    const count = Math.ceil(viewportHeight / rowHeight) + 6;
    return { start: startIndex, visible: sources.slice(startIndex, startIndex + count) };
  }, [scrollTop, sources]);
  const onScroll = (event: UIEvent<HTMLDivElement>) => setScrollTop(event.currentTarget.scrollTop);
  return <div className="virtual-import-table" role="table" aria-label="Imported data sources">
    <div className="import-table-head" role="row"><span>Source</span><span>Provider</span><span>Rows</span><span>Quality</span><span>Status</span></div>
    <div className="virtual-import-viewport" onScroll={onScroll} style={{ maxHeight: Math.min(viewportHeight, Math.max(rowHeight, sources.length * rowHeight)) }}>
      <div style={{ height: sources.length * rowHeight, position: "relative" }}>
        <div style={{ transform: `translateY(${start * rowHeight}px)` }}>{visible.map((source, offset) => <div className="import-row" role="row" aria-rowindex={start + offset + 2} key={source.id} style={{ minHeight: rowHeight }}>
          <div><b>{source.source_name}</b><small>{formatBytes(source.byte_size)} · {source.raw_sha256.slice(0, 12)}… · <button className="inline-review" type="button" onClick={() => onReview(source.id)}>Review</button></small></div>
          <span>{source.provider.replaceAll("_", " ")}</span><span>{source.accepted_rows.toLocaleString()} accepted</span><span>{source.data_quality_score ?? "—"}/100</span><StatusBadge tone={sourceTone(source)}>{sourceLabel(source)}</StatusBadge>
        </div>)}</div>
      </div>
    </div>
    <p className="table-performance-note">Showing {sources.length.toLocaleString()} source records with a virtualized viewport for fast keyboard and scroll interaction.</p>
  </div>;
}
