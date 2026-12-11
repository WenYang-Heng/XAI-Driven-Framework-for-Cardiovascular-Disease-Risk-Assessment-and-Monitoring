import { createContext, useContext } from 'react';
import type { DomainExpertUser } from './types';

type ClinicianContextValue = { clinicianId: string; currentUser?: DomainExpertUser };

export const ClinicianContext = createContext<ClinicianContextValue | null>(null);

/** The signed-in clinician, available to every page under the clinician routes. */
export function useClinician(): ClinicianContextValue {
  const value = useContext(ClinicianContext);
  if (!value) {
    throw new Error("useClinician must be used inside ClinicianApp.");
  }
  return value;
}
