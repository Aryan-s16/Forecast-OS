import { OptimizationWorkspace } from "../../../components/optimization-workspace";
import { PageHeading, StatusBadge } from "../../../components/ui";

export default function BudgetSimulatorPage() { return <><PageHeading eyebrow="BUDGET OPTIMIZATION" title="Allocate with evidence and guardrails" description="Turn a completed calibrated forecast into a versioned, constraint-aware channel allocation. Review and export locally; ForecastOS never changes an ad-platform budget." action={<StatusBadge tone="positive">Phase 6 constrained optimizer</StatusBadge>} /><OptimizationWorkspace /></>; }
