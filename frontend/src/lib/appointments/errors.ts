export type AppointmentErrorCode =
  | "SLOT_TAKEN"
  | "CANCEL_TOO_LATE"
  | "NOT_FOUND"
  | "NOT_ALLOWED"
  | "INVALID_INPUT"
  /** 401: the sign-in session is missing or has expired. */
  | "UNAUTHENTICATED"
  /** server-api could not be reached or failed unexpectedly. */
  | "UNAVAILABLE";

export class AppointmentError extends Error {
  readonly code: AppointmentErrorCode;

  constructor(code: AppointmentErrorCode, message: string) {
    super(message);
    this.name = "AppointmentError";
    this.code = code;
  }
}

export function isAppointmentError(error: unknown, code?: AppointmentErrorCode): error is AppointmentError {
  return error instanceof AppointmentError && (code === undefined || error.code === code);
}

export function errorMessage(error: unknown, fallback = "Something went wrong. Please try again.") {
  return error instanceof Error && error.message ? error.message : fallback;
}
