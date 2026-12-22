/** What a what-if left out and why (LDL, someone else, medicine, an unclear value). The sentences come from the server. */
export function WhatIfExplanations({ lines }: { lines?: string[] }) {
  if (!lines?.length) return null;
  return (
    <ul aria-label="Not included in this estimate" className="grid gap-1.5 rounded-xl bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-900">
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}
