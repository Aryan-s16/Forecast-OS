"use client";

import { createContext, ReactNode, useContext, useEffect, useMemo, useState } from "react";

export type Scenario = "Expected" | "Upside" | "Downside";
export type Theme = "dark" | "light";

type ForecastValues = { revenue: number; roas: string; profit: number; confidence: number };
type ForecastContextValue = {
  scenario: Scenario;
  setScenario: (scenario: Scenario) => void;
  google: number;
  setGoogle: (value: number) => void;
  meta: number;
  setMeta: (value: number) => void;
  values: ForecastValues;
  theme: Theme;
  setTheme: (theme: Theme) => void;
  announce: (message: string) => void;
  notice: string | null;
  clearNotice: () => void;
};

const ForecastContext = createContext<ForecastContextValue | null>(null);

export function ForecastProvider({ children }: { children: ReactNode }) {
  const [scenario, setScenario] = useState<Scenario>("Expected");
  const [google, setGoogle] = useState(46);
  const [meta, setMeta] = useState(31);
  const [theme, setThemeState] = useState<Theme>("dark");
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    const savedTheme = window.localStorage.getItem("forecastos-theme");
    if (savedTheme !== "light" && savedTheme !== "dark") return;
    const frame = window.requestAnimationFrame(() => setThemeState(savedTheme));
    return () => window.cancelAnimationFrame(frame);
  }, []);

  const values = useMemo(() => {
    const scenarioMultiplier = scenario === "Upside" ? 1.15 : scenario === "Downside" ? 0.84 : 1;
    const allocationLift = 1 + (google - 46) * 0.004 + (meta - 31) * 0.002;
    const revenue = Math.round(1248000 * scenarioMultiplier * allocationLift);
    return {
      revenue,
      roas: (4.32 * scenarioMultiplier * allocationLift).toFixed(2),
      profit: Math.round(revenue * 0.322),
      confidence: scenario === "Downside" ? 74 : scenario === "Upside" ? 86 : 82,
    };
  }, [google, meta, scenario]);

  function setTheme(themeValue: Theme) {
    setThemeState(themeValue);
    window.localStorage.setItem("forecastos-theme", themeValue);
  }

  const value = { scenario, setScenario, google, setGoogle, meta, setMeta, values, theme, setTheme, announce: setNotice, notice, clearNotice: () => setNotice(null) };
  return <ForecastContext.Provider value={value}>{children}</ForecastContext.Provider>;
}

export function useForecast() {
  const context = useContext(ForecastContext);
  if (!context) throw new Error("useForecast must be used inside ForecastProvider");
  return context;
}

export function money(value: number) { return `₹${(value / 100000).toFixed(2)}L`; }
