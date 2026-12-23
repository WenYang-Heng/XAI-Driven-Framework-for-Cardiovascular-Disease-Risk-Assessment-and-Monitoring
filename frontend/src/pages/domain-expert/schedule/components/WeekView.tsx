import type { ComponentProps } from "react";
import { TimeGrid } from "./TimeGrid";

/** Seven-day grid; scrolls horizontally inside its own frame on narrow screens. */
export function WeekView(props: Omit<ComponentProps<typeof TimeGrid>, "minColumnWidth">) {
  return <TimeGrid {...props} minColumnWidth={88} />;
}
