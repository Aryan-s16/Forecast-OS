import { ModelTrainingPanel } from "../../../components/model-training-panel";
import { PageHeading, StatusBadge } from "../../../components/ui";

export default function ForecastStudioPage() {
  return <>
    <PageHeading
      eyebrow="FORECAST STUDIO"
      title="Forecast with calibrated confidence"
      description="Build a real daily-revenue forecast from the canonical warehouse, then inspect its five percentile bands, simulated outcomes, calibration coverage, and risk."
      action={<StatusBadge tone="positive">Phase 5 uncertainty engine</StatusBadge>}
    />
    <ModelTrainingPanel />
  </>;
}
