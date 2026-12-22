/** Notes on an estimate: what was left out, or why the number did not move. The sentences come from the server. */
export function WhatIfExplanations({ lines }: { lines?: string[] }) {
  if (!lines?.length) return null;
  return (
    <ul aria-label="Notes on this estimate" className="grid gap-1.5 rounded-xl bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}
