import { differenceInCalendarDays, parseISO } from "date-fns";
import { createSeedData, type MockState } from "./mockData";

export const MOCK_STORAGE_KEY = "cardioxai.mock.appointments.v9";

/** Seed dates are relative to the day they were created; reseed after this many days so the demo stays current. */
const MAX_SEED_AGE_DAYS = 7;

const ARRAY_FIELDS = [
  "doctors",
  "patients",
  "assignments",
  "settings",
  "rules",
  "exceptions",
  "appointments",
] as const satisfies readonly (keyof MockState)[];

let state: MockState | null = null;

function isMockState(value: unknown): value is MockState {
  if (typeof value !== "object" || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    record.version === 1 &&
    typeof record.seeded_on === "string" &&
    ARRAY_FIELDS.every((field) => Array.isArray(record[field]))
  );
}

function isFresh(saved: MockState, now: Date) {
  return differenceInCalendarDays(now, parseISO(saved.seeded_on)) <= MAX_SEED_AGE_DAYS;
}

function readStorage(now: Date): MockState | null {
  try {
    const raw = window.localStorage.getItem(MOCK_STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    return isMockState(parsed) && isFresh(parsed, now) ? parsed : null;
  } catch {
    return null;
  }
}

function writeStorage(next: MockState) {
  try {
    window.localStorage.setItem(MOCK_STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Storage can be full, blocked or unavailable (private mode). The in-memory copy still works.
  }
}

export function getState(): MockState {
  if (!state) {
    const now = new Date();
    state = readStorage(now) ?? createSeedData(now);
    writeStorage(state);
  }
  return state;
}

export function updateState(update: (current: MockState) => MockState): MockState {
  state = update(getState());
  writeStorage(state);
  return state;
}

export function resetMockData(): MockState {
  state = createSeedData(new Date());
  writeStorage(state);
  return state;
}

export function createId(prefix: string) {
  const random =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
  return `${prefix}-${random}`;
}

// Another tab changed the demo data: drop the cached copy so the next read picks it up.
if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (event.key === MOCK_STORAGE_KEY || event.key === null) state = null;
  });
}
