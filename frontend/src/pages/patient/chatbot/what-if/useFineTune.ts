import { useCallback, useEffect, useRef, useState } from "react";
import type { ChatbotWhatIf, WhatIfLevers } from "../chatbotApi";
import { absoluteLevers, liveCard, loadBaseline, sameLevers, scenarioFor, simulate, withLever, type Intake } from "./fineTune";

const DEBOUNCE_MS = 180;

export type FineTune = ReturnType<typeof useFineTune>;

/**
 * Live fine-tune state for one card. Taps are debounced; each request carries a sequence number and the
 * previous one is aborted, so a slow early answer can never overwrite a newer tap. While nothing differs
 * from the card's own levers the card's own (server) numbers are shown and no request is made.
 * `preset`: saved values that are already loaded, and changes made earlier to continue with (the editor). Must not change.
 */
export function useFineTune(card: ChatbotWhatIf, userId: string | undefined, active: boolean, preset?: { baseline: Intake; levers: WhatIfLevers }) {
  const [baseline, setBaseline] = useState<Intake | null>(preset?.baseline ?? null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [initial, setInitial] = useState<WhatIfLevers | null>(() => (preset ? absoluteLevers(card.levers, preset.baseline) : null));
  const [levers, setLevers] = useState<WhatIfLevers | null>(preset?.levers ?? null);
  const [live, setLive] = useState<ChatbotWhatIf | null>(null);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const seqRef = useRef(0);
  const controllerRef = useRef<AbortController | null>(null);
  const timerRef = useRef<number | null>(null);

  // Load the saved assessment the first time the panel opens.
  useEffect(() => {
    if (!active || baseline || !userId) return;
    const controller = new AbortController();
    loadBaseline(userId, card.assessment_id, controller.signal)
      .then((loaded) => {
        const start = absoluteLevers(card.levers, loaded);
        setBaseline(loaded);
        setInitial(start);
        setLevers(start);
        setLoadError(null);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setLoadError(error instanceof Error ? error.message : "Your saved values couldn't be loaded.");
      });
    return () => controller.abort();
  }, [active, baseline, userId, card.assessment_id, card.levers]);

  useEffect(
    () => () => {
      controllerRef.current?.abort();
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    },
    [],
  );

  const dirty = Boolean(levers && initial && !sameLevers(levers, initial));

  const run = useCallback(
    (next: WhatIfLevers) => {
      if (!baseline) return;
      const seq = ++seqRef.current;
      controllerRef.current?.abort();
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
      if (initial && sameLevers(next, initial)) {
        // Back to the card's own scenario: its numbers are already on screen.
        setPending(false);
        setFailed(false);
        setLive(null);
        return;
      }
      setPending(true);
      timerRef.current = window.setTimeout(() => {
        const controller = new AbortController();
        controllerRef.current = controller;
        simulate(baseline, scenarioFor(baseline, next), controller.signal)
          .then((result) => {
            if (seq !== seqRef.current) return;
            setLive(liveCard(result, card, next, baseline));
            setFailed(false);
            setPending(false);
          })
          .catch(() => {
            if (seq !== seqRef.current || controller.signal.aborted) return;
            setLive(null);
            setFailed(true);
            setPending(false);
          });
      }, DEBOUNCE_MS);
    },
    [baseline, card, initial],
  );

  // Changes made earlier are scored again on opening.
  useEffect(() => {
    if (preset && Object.keys(preset.levers).length) run(preset.levers);
  }, [preset, run]);

  const setLever = useCallback(
    (lever: string, spec: Record<string, unknown> | null) => {
      if (!levers || !baseline) return;
      const next = withLever(levers, lever, spec, baseline);
      setLevers(next);
      run(next);
    },
    [baseline, levers, run],
  );

  const reset = useCallback(() => {
    if (!initial) return;
    setLevers(initial);
    run(initial);
  }, [initial, run]);

  const retry = useCallback(() => {
    if (levers) run(levers);
  }, [levers, run]);

  return {
    ready: Boolean(baseline && levers),
    baseline,
    levers: levers ?? {},
    loadError,
    dirty,
    pending,
    failed,
    /** The tuned result once scored; null while the card's own numbers apply. */
    live: dirty && !failed ? live : null,
    setLever,
    reset,
    retry,
  };
}
