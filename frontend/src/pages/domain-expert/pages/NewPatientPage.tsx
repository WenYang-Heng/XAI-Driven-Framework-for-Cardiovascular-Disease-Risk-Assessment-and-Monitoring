import { useNavigate, useSearchParams } from 'react-router-dom';
import { useClinician } from '../ClinicianContext';
import { PageHeader } from '../../../components/workspace';
import { NewPatientForm } from '../components/Patients';

/** /patients/new. With ?then=assess (from the new-assessment flow) it continues to the assessment form. */
export function NewPatientPage() {
  const { clinicianId } = useClinician();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const continueToAssessment = params.get("then") === "assess";

  return (
    <>
      <PageHeader
        title="New patient"
        crumbs={[{ label: "Patients", to: "/patients" }, { label: "New patient" }]}
      />
      <NewPatientForm
        clinicianId={clinicianId}
        onCancel={() => navigate(-1)}
        onCreated={(patient) =>
          navigate(
            continueToAssessment ? `/assessments/new?patient=${patient.patient_case_id}` : `/patients/${patient.patient_case_id}`,
            { replace: true },
          )
        }
      />
    </>
  );
}
