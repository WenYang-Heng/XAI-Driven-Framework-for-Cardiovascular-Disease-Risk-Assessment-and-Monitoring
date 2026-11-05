import type { ComponentProps } from "react";
import { TimeGrid } from "./TimeGrid";

/** Single-day column; the default on small screens. */
export function DayView(props: Omit<ComponentProps<typeof TimeGrid>, "minColumnWidth">) {
  return <TimeGrid {...props} />;
}
