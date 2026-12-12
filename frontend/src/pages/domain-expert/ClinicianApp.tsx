import { LogIn } from 'lucide-react';
import { Navigate, Outlet, Route, Routes } from 'react-router-dom';
import type { DomainExpertUser } from './types';
import { ClinicianContext } from './ClinicianContext';
import { ClinicianShell } from './components/Layout';
import { EmptyState } from './components/Shared';
import { HomePage } from './pages/HomePage';
import { PatientsPage } from './pages/PatientsPage';
import { NewPatientPage } from './pages/NewPatientPage';
import { PatientDetailPage } from './pages/PatientDetailPage';
import { AssessmentsPage } from './pages/AssessmentsPage';
import { NewAssessmentPage } from './pages/NewAssessmentPage';
import { AssessmentResultPage } from './pages/AssessmentResultPage';
import { ModelPage } from './pages/ModelPage';
import { SchedulePage } from './schedule/SchedulePage';
import { PlanReviewsPage } from './reviews/PlanReviewsPage';
import { PlanReviewPage } from './reviews/PlanReviewPage';

/**
 * Clinician workspace. Every screen has its own URL:
 *   /home · /patients · /patients/new · /patients/:patientId
 *   /assessments · /assessments/new · /assessments/:assessmentId · /reviews · /reviews/:planId · /schedule · /model
 */
export function ClinicianApp({ currentUser, onLogout }: { currentUser?: DomainExpertUser; onLogout?: () => void }) {
  if (!currentUser?.id) {
    return (
      <div className="p-8">
        <EmptyState icon={LogIn} title="Sign in required" description="Sign in with a clinician account to see your patients." />
      </div>
    );
  }

  return (
    <ClinicianContext.Provider value={{ clinicianId: currentUser.id, currentUser }}>
      <Routes>
        <Route element={<ClinicianShell onLogout={onLogout} />}>
          <Route path="/home" element={<HomePage />} />
          <Route path="/patients" element={<PatientsPage />} />
          <Route path="/patients/new" element={<NewPatientPage />} />
          <Route path="/patients/:patientId" element={<PatientDetailPage />} />
          <Route path="/assessments" element={<AssessmentsPage />} />
          <Route path="/assessments/new" element={<NewAssessmentPage />} />
          <Route path="/assessments/:assessmentId" element={<AssessmentResultPage />} />
          {/* Same centred width as the patient's pages (PatientDashboard: max-w-6xl). */}
          <Route element={<div className="mx-auto w-full max-w-6xl"><Outlet /></div>}>
            <Route path="/reviews" element={<PlanReviewsPage />} />
            <Route path="/reviews/:planId" element={<PlanReviewPage />} />
          </Route>
          <Route path="/schedule" element={<SchedulePage doctorUserId={currentUser.id} />} />
          <Route path="/model" element={<ModelPage />} />
          <Route path="*" element={<Navigate to="/home" replace />} />
        </Route>
      </Routes>
    </ClinicianContext.Provider>
  );
}
