import { useCallback, useState } from "react";
import type { RiskLevel, ScenarioInputs, SimulationResult } from "./simulatorApi";

/**
 * Saved what-if scenarios live in this browser only (localStorage), per user.
 * They are not sent to the server, so they do not appear on other devices.
 */
export type SavedScenario = {
  id: string;
  name: string;
  savedAt: string;
  assessmentId: string;
  inputs: ScenarioInputs;
  /** Result when saved; the Compare tab re-scores against the latest assessment. */
  snapshot: {
    baselinePercentage: number;
    scenarioPercentage: number;
    scenarioCategory: RiskLevel;
    changes: { label: string; from: string; to: string }[];
    warningCount: number;
  };
};

export const MAX_SAVED_SCENARIOS = 6;

const storageKey = (userId: string) => `cardioxai.simulator.scenarios.v1:${userId}`;

function read(userId: string): SavedScenario[] {
  try {
    const raw = window.localStorage.getItem(storageKey(userId));
    const parsed = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function write(userId: string, scenarios: SavedScenario[]) {
  try {
    window.localStorage.setItem(storageKey(userId), JSON.stringify(scenarios));
  } catch {
    // Storage can be unavailable (private mode, quota); scenarios then last for this visit only.
  }
}

export function useSavedScenarios(userId: string) {
  const [scenarios, setScenarios] = useState<SavedScenario[]>(() => read(userId));

  const update = useCallback(
    (next: (current: SavedScenario[]) => SavedScenario[]) => {
      setScenarios((current) => {
        const value = next(current);
        write(userId, value);
        return value;
      });
    },
    [userId],
  );

  const save = useCallback(
    (name: string, assessmentId: string, inputs: ScenarioInputs, result: SimulationResult) => {
      const scenario: SavedScenario = {
        id: typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : String(Date.now()),
        name,
        savedAt: new Date().toISOString(),
        assessmentId,
        inputs,
        snapshot: {
          baselinePercentage: result.baseline.risk_percentage,
          scenarioPercentage: result.scenario.risk_percentage,
          scenarioCategory: result.scenario.risk_category,
          changes: result.changes.map((change) => ({ label: change.label, from: change.from_value, to: change.to_value })),
          warningCount: result.safety_warnings.filter((warning) => warning.severity !== "info").length,
        },
      };
      update((current) => [scenario, ...current].slice(0, MAX_SAVED_SCENARIOS));
    },
    [update],
  );

  const remove = useCallback((id: string) => update((current) => current.filter((item) => item.id !== id)), [update]);

  return { scenarios, save, remove, isFull: scenarios.length >= MAX_SAVED_SCENARIOS };
}
