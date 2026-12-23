type PreviewQueueOptions<T> = {
  /** Fast taps within this time ask once, for the last value. */
  delay: number;
  onPending: () => void;
  onResult: (result: T) => void;
  onFailure: () => void;
};

/**
 * One preview at a time, the newest wins: a new one aborts the one before, and an answer or a failure that still
 * arrives for an older one is ignored. No React, so it is tested on its own.
 */
export function createPreviewQueue<T>({ delay, onPending, onResult, onFailure }: PreviewQueueOptions<T>) {
  let newest = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let controller: AbortController | undefined;

  /** Drop what is waiting or on its way; nothing is reported for it. */
  const cancel = () => {
    newest += 1;
    clearTimeout(timer);
    controller?.abort();
  };

  const run = (task: (signal: AbortSignal) => Promise<T>) => {
    cancel();
    const mine = newest;
    onPending();
    timer = setTimeout(() => {
      controller = new AbortController();
      task(controller.signal).then(
        (result) => mine === newest && onResult(result),
        () => mine === newest && onFailure(),
      );
    }, delay);
  };

  return { run, cancel };
}
