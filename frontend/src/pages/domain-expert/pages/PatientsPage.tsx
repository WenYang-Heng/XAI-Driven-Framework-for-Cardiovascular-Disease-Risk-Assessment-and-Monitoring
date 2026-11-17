import { useNavigate } from 'react-router-dom';
import { useClinician } from '../ClinicianContext';
import { PageHeader } from '../components/Layout';
import { Patients } from '../components/Patients';

export function PatientsPage() {
  const { clinicianId } = useClinician();
  const navigate = useNavigate();
  return (
    <>
      <PageHeader title="Patients" />
      <Patients
        clinicianId={clinicianId}
        onOpenPatient={(patientCaseId) => navigate(`/patients/${patientCaseId}`)}
        onNewPatient={() => navigate("/patients/new")}
      />
    </>
  );
}
