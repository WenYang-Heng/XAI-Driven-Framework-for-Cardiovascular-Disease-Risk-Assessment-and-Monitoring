import { useEffect, useState } from "react";
import { Users } from "lucide-react";
import { Badge } from "../../../../components/ui/Badge";
import { Card } from "../../../../components/ui/Card";
import { Notice } from "../../../../components/ui/Notice";
import { DemoDataControls } from "../../../../components/scheduling/DemoDataControls";
import { formatShortDate, formatTime } from "../../../../components/scheduling/format";
import { RISK_META } from "../../../../components/scheduling/labels";
import { errorMessage, listMyPatients, type DoctorPatient } from "../../../../lib/appointments/appointmentsService";

export function MyPatientsPage({ doctorUserId }: { doctorUserId?: string }) {
  if (!doctorUserId) return <Notice tone="warning">Sign in to view your patients.</Notice>;
  return <PatientsList doctorUserId={doctorUserId} />;
}

function RiskBadge({ patient }: { patient: DoctorPatient }) {
  return patient.risk_level ? (
    <Badge tone={RISK_META[patient.risk_level].tone}>{RISK_META[patient.risk_level].label}</Badge>
  ) : (
    <Badge tone="slate">Not assessed</Badge>
  );
}

function nextLabel(patient: DoctorPatient) {
  const next = patient.next_appointment;
  return next ? `${formatShortDate(next.starts_at)}, ${formatTime(next.starts_at)}` : "None booked";
}

function PatientsList({ doctorUserId }: { doctorUserId: string }) {
  const [patients, setPatients] = useState<DoctorPatient[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    listMyPatients(doctorUserId)
      .then((items) => {
        if (!active) return;
        setPatients(items);
        setError(null);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason, "We couldn't load your patients."));
      });
    return () => {
      active = false;
    };
  }, [doctorUserId, version]);

  return (
    <section className="grid gap-6">
      <div className="flex justify-end">
        <DemoDataControls onReset={() => setVersion((value) => value + 1)} />
      </div>
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {patients === null && !error ? <div aria-hidden="true" className="h-64 animate-pulse rounded-[22px] bg-slate-100" /> : null}

      {patients && patients.length === 0 ? (
        <Card className="grid justify-items-center gap-2 p-10 text-center">
          <Users aria-hidden="true" className="h-8 w-8 text-slate-400" />
          <p className="font-semibold text-slate-950">No assigned patients yet</p>
        </Card>
      ) : null}

      {patients && patients.length > 0 ? (
        <Card className="overflow-hidden">
          <table className="hidden w-full text-left text-sm md:table">
            <caption className="sr-only">Patients assigned to you</caption>
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th scope="col" className="px-6 py-3">Patient</th>
                <th scope="col" className="px-6 py-3">Latest risk</th>
                <th scope="col" className="px-6 py-3">Next appointment</th>
                <th scope="col" className="px-6 py-3 text-right">Completed sessions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {patients.map((patient) => (
                <tr key={patient.patient_id}>
                  <th scope="row" className="px-6 py-4 font-semibold text-slate-950">{patient.full_name}</th>
                  <td className="px-6 py-4"><RiskBadge patient={patient} /></td>
                  <td className="px-6 py-4 text-slate-700">{nextLabel(patient)}</td>
                  <td className="px-6 py-4 text-right text-slate-700">{patient.past_session_count}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <ul className="divide-y divide-slate-100 md:hidden">
            {patients.map((patient) => (
              <li key={patient.patient_id} className="grid gap-2 p-4">
                <div className="flex items-center justify-between gap-2">
                  <p className="font-semibold text-slate-950">{patient.full_name}</p>
                  <RiskBadge patient={patient} />
                </div>
                <p className="text-sm text-slate-600">Next: {nextLabel(patient)}</p>
                <p className="text-sm text-slate-500">Completed sessions: {patient.past_session_count}</p>
              </li>
            ))}
          </ul>
        </Card>
      ) : null}
    </section>
  );
}
