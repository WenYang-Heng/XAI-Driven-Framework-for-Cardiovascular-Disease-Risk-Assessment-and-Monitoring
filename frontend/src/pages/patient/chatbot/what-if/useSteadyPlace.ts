import { useCallback, useLayoutEffect, useRef } from "react";

/**
 * Keeps the controls where they were tapped while the result above them changes height (a warning appears, an explanation
 * gets shorter): the nearest [data-steady-scroll] scrolls by the difference. `settled` ends it, so the reader's own scrolling is never undone.
 */
export function useSteadyPlace(settled: boolean) {
  const controls = useRef<HTMLDivElement>(null);
  const place = useRef<number | null>(null);

  const hold = useCallback(() => {
    place.current = controls.current?.getBoundingClientRect().top ?? null;
  }, []);

  useLayoutEffect(() => {
    if (place.current === null || !controls.current) return;
    const moved = controls.current.getBoundingClientRect().top - place.current;
    const thread = controls.current.closest("[data-steady-scroll]");
    if (moved && thread) thread.scrollTop += moved;
    if (settled) place.current = null;
  });

  return { controls, hold };
}
