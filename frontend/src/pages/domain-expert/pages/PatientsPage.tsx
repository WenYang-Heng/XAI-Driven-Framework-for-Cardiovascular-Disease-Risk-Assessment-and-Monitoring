import { useNavigate } from 'react-router-dom';
import { UserPlus } from 'lucide-react';
import { useClinician } from '../ClinicianContext';
import { ButtonLink } from '../../../components/ui/Button';
import { PageHeader } from '../../../components/workspace';
import { Patients } from '../components/Patients';

export function PatientsPage() {
  const { clinicianId } = useClinician();
  const navigate = useNavigate();
  return (
    <>
      <PageHeader
        title="Patients"
        actions={<ButtonLink to="/patients/new" variant="secondary"><UserPlus className="h-4 w-4" aria-hidden="true" />New patient</ButtonLink>}
      />
      <Patients clinicianId={clinicianId} onNewPatient={() => navigate("/patients/new")} />
    </>
  );
}
