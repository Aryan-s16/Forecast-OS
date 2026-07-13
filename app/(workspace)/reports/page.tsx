import { ExecutiveWorkspace } from "../../../components/executive-workspace";
import { PageHeading, StatusBadge } from "../../../components/ui";

export default function ReportsPage() {
  return <>
    <PageHeading
      eyebrow="EXECUTIVE DECISION LAYER"
      title="Review evidence, then carry a decision forward"
      description="Turn one grounded brief into a replayable decision record with transparent health scoring, constrained scenarios, assumptions, reviewed board artifacts, and evidence-bound questions."
      action={<StatusBadge tone="positive">Phase 8 live</StatusBadge>}
    />
    <ExecutiveWorkspace />
  </>;
}
