import { useCallback, useEffect, useState } from "react";
import type { ChatbotWhatIf, WhatIfLevers } from "../chatbotApi";
import { absoluteLevers, liveCard, loadBaseline, sameLevers, scenarioFor, simulate, withLever, type Intake } from "./fineTune";
import { createPreviewQueue } from "./previewQueue";

const DEBOUNCE_MS = 180;

export type FineTune = ReturnType<typeof useFineTune>;

/**
 * Live fine-tune state for one card. Fast taps ask once and the newest answer wins (`previewQueue.ts`). While nothing differs
 * from the card's own levers the card's own (server) numbers are shown and no request is made.
 * `preset`: saved values that are already loaded, and changes made earlier to continue with (the editor). Must not change.
 * `resume`: changes made on this card before it was last closed; only read the first time.
 */
export function useFineTune(card: ChatbotWhatIf, userId: string | undefined, active: boolean, preset?: { baseline: Intake; levers: WhatIfLevers }, resume?: WhatIfLevers) {
  const [baseline, setBaseline] = useState<Intake | null>(preset?.baseline ?? null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [initial, setInitial] = useState<WhatIfLevers | null>(() => (preset ? absoluteLevers(card.levers, preset.baseline) : null));
  const [levers, setLevers] = useState<WhatIfLevers | null>(preset?.levers ?? null);
  const [live, setLive] = useState<ChatbotWhatIf | null>(null);
  const [pending, setPending] = useState(false);
  const [resumed, setResumed] = useState(() => (resume && !sameLevers(resume, card.levers) ? resume : null));
  const [failed, setFailed] = useState(false);
  const [previews] = useState(() =>
    createPreviewQueue<ChatbotWhatIf>({
      delay: DEBOUNCE_MS,
      onPending: () => setPending(true),
      onResult: (result) => {
        setLive(result);
        setFailed(false);
        setPending(false);
      },
      onFailure: () => {
        setLive(null);
        setFailed(true);
        setPending(false);
      },
    }),
  );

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

  useEffect(() => previews.cancel, [previews]);

  const dirty = Boolean(levers && initial && !sameLevers(levers, initial));

  const run = useCallback(
    (next: WhatIfLevers) => {
      if (!baseline) return;
      if (initial && sameLevers(next, initial)) {
        // Back to the card's own scenario: its numbers are already on screen.
        previews.cancel();
        setPending(false);
        setFailed(false);
        setLive(null);
        return;
      }
      previews.run(async (signal) => liveCard(await simulate(baseline, scenarioFor(baseline, next), signal), card, next, baseline));
    },
    [baseline, card, initial, previews],
  );

  // Changes made earlier are scored again on opening.
  useEffect(() => {
    if (preset && Object.keys(preset.levers).length) run(preset.levers);
  }, [preset, run]);

  // The same once the saved values are there, for a card that was adjusted before the chat was closed.
  useEffect(() => {
    if (!resumed || !baseline) return;
    const levers = absoluteLevers(resumed, baseline);
    setResumed(null);
    setLevers(levers);
    run(levers);
  }, [baseline, resumed, run]);

  const setLever = useCallback(
    (lever: string, spec: Record<string, unknown> | null) => {
      if (!levers || !baseline) return;
      const next = withLever(levers, lever, spec, baseline);
      setLevers(next);
      run(next);
    },
    [baseline, levers, run],
  );

  /** Other changes in place of these, in one step. */
  const replace = useCallback(
    (next: WhatIfLevers) => {
      setLevers(next);
      run(next);
    },
    [run],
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
    /** Also true from the first change until its request goes out, and while earlier changes wait for the saved values. */
    pending: pending || (dirty && !live && !failed) || Boolean(resumed && !loadError),
    failed,
    /** The tuned result once scored; null while the card's own numbers apply. */
    live: dirty && !failed ? live : null,
    setLever,
    replace,
    reset,
    retry,
  };
}
