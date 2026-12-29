import { useEffect, useState } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { Plus } from 'lucide-react';
import type { NavKey } from '../types';
import { navMeta } from '../constants';
import { useClinician } from '../ClinicianContext';
import { reviewsApi } from '../reviewsApi';
import { WorkspaceShell } from '../../../components/workspace';

const newAssessment = "/assessments/new";

/** Menu and page area shared by every clinician route. */
export function ClinicianShell({ onLogout }: { onLogout?: () => void }) {
  const { currentUser } = useClinician();
  const { pathname } = useLocation();
  const waiting = useWaitingReviews();
  const items = (Object.entries(navMeta) as [NavKey, (typeof navMeta)[NavKey]][]).map(([id, { label, path, icon }]) => ({
    id,
    label,
    icon,
    to: path,
    // A result or a patient still belongs to its list. The new assessment form has its own button.
    active: pathname === path || (pathname.startsWith(`${path}/`) && pathname !== newAssessment),
    waiting: id === "reviews" ? waiting : 0,
  }));
  return (
    <WorkspaceShell
      area="Clinician workspace"
      home="/home"
      groups={[{ items }]}
      action={{ label: "New assessment", icon: Plus, to: newAssessment }}
      user={currentUser}
      onLogout={onLogout}
    >
      <Outlet />
    </WorkspaceShell>
  );
}

/** Plans waiting for this doctor's review, refreshed on each page change (0 when the queue can't be read). */
function useWaitingReviews() {
  const { pathname } = useLocation();
  const [count, setCount] = useState(0);
  useEffect(() => {
    let current = true;
    reviewsApi
      .queue("not_reviewed")
      .then((plans) => current && setCount(plans.length))
      .catch(() => current && setCount(0));
    return () => {
      current = false;
    };
  }, [pathname]);
  return count;
}
