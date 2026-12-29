import { sessionFetch } from "../../../lib/supabase";
import { API_BASE_URL } from "../../domain-expert/constants";
import { TEHRAN_METHOD } from "../risk-explorer/comparison";
import type { Questions } from "./checkIn";

/** Which questions the server scores now. Asked again before a new check-in, because it can change while the page is open. */
export async function loadQuestions(): Promise<Questions> {
  const response = await sessionFetch(`${API_BASE_URL}/api/patient-assessments/form`);
  if (!response.ok) throw new Error("The assessment can't be opened right now. Please try again in a few minutes.");
  return (await response.json()).risk_model === TEHRAN_METHOD ? TEHRAN_METHOD : "fasterrisk_score_card";
}
