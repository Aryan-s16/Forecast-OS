import { IntelligenceWorkspace } from "../../../components/intelligence-workspace";
import { PageHeading, StatusBadge } from "../../../components/ui";

export default function InsightsPage() {
  return <>
    <PageHeading
      eyebrow="GROUNDED INTELLIGENCE"
      title="Ground evidence into a decision"
      description="Create a reproducible executive brief from a completed calibrated forecast, its linked optimization, source quality, and an immutable evidence bundle."
      action={<StatusBadge tone="positive">Phase 7 evidence layer</StatusBadge>}
    />
    <IntelligenceWorkspace />
  </>;
}
