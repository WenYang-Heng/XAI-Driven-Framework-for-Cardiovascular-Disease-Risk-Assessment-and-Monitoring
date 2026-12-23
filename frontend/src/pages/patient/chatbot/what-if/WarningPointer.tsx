import { TriangleAlert } from "lucide-react";
import type { WhatIfWarning } from "../chatbotApi";
import { isDanger } from "./WarningBanner";

/** Names the warning next to the controls: its full text is above, which on a phone can be out of view while adjusting. */
export function WarningPointer({ warnings, onOpen }: { warnings: WhatIfWarning[]; onOpen: () => void }) {
  if (!warnings.length) return null;
  const danger = isDanger(warnings);
  return (
    <button
      type="button"
      onClick={onOpen}
      className={`flex min-h-[44px] w-full items-center gap-2 rounded-lg px-3 text-left ${danger ? "bg-rose-50 text-rose-900" : "bg-amber-50 text-amber-900"}`}
    >
      <TriangleAlert aria-hidden="true" className="h-4 w-4 shrink-0" />
      <span className="text-xs font-semibold leading-5">
        <span className="sr-only">Warning: </span>
        {(warnings.find((warning) => warning.severity === "danger") ?? warnings[0]).title}
        <span className="font-normal"> · read more above</span>
      </span>
    </button>
  );
}
