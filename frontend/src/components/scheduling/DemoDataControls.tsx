import { useState } from "react";
import { RotateCcw } from "lucide-react";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { isMockAppointments, resetDemoData } from "../../lib/appointments/appointmentsService";

/** "Demo data" badge and reset button; renders nothing outside mock mode. */
export function DemoDataControls({ onReset }: { onReset: () => void }) {
  const [resetting, setResetting] = useState(false);
  if (!isMockAppointments) return null;

  const reset = async () => {
    setResetting(true);
    try {
      await resetDemoData();
      onReset();
    } finally {
      setResetting(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Badge tone="amber" title="Fictional sample data stored only in this browser">
        Demo data
      </Badge>
      <Button variant="ghost" onClick={reset} disabled={resetting}>
        <RotateCcw aria-hidden="true" className="h-4 w-4" />
        {resetting ? "Resetting…" : "Reset demo data"}
      </Button>
    </div>
  );
}
