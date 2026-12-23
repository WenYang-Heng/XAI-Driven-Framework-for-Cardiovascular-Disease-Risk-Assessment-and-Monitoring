# Appointments

Doctor-patient booking. `appointmentsService.ts` is **the only module the UI imports**: each function calls
`server-api` at `/api/appointments` (see `server-api/app/routers/appointments.py`), or fictional in-browser demo data
when `VITE_USE_MOCK_APPOINTMENTS=true`.

## Real API (default)

- Every request sends the Supabase session token (`sessionHeaders()`); the server takes the user from it. The
  `userId` / `doctorUserId` arguments are only used by demo mode. Request bodies never carry user ids or names:
  the server rejects unknown fields.
- Responses are unwrapped from `{"success": true, ...}`. Errors `{"success": false, "code", "message"}` become
  `AppointmentError` with the same code (`SLOT_TAKEN`, `CANCEL_TOO_LATE`, `NOT_FOUND`, `NOT_ALLOWED`,
  `INVALID_INPUT`); a 401 becomes `UNAUTHENTICATED`, a network failure or unexpected error `UNAVAILABLE`.
- A patient without a doctor is assigned to the first doctor accepting new patients on their first booking.
  A clinician's first schedule request creates a default profile and hours.
- Booking, rescheduling and cancelling create, move or remove the linked reminders (`public.reminders`,
  `linked_item = "appointment:<id>"`) in the same transaction; book and reschedule return the reminders as
  `{appointment, reminders}`. Clinic cancels, completed and no-show also remove them. The frontend never edits
  appointment reminders itself.
- Slots are grouped by the browser's timezone (`tz` query parameter); times are UTC ISO strings.

## Demo mode (`VITE_USE_MOCK_APPOINTMENTS=true`)

- Data lives in memory and in `localStorage` under **`cardioxai.mock.appointments.v9`**, reseeded when empty,
  unreadable or more than 7 days old (seed dates are relative to the day they were created).
- Per browser only. A patient with no assignment is treated as assigned to the first demo doctor; any signed-in
  domain expert acts as the first demo doctor. Bookings create no reminders.

## Files

| File | Role |
|---|---|
| `types.ts` | Domain types (field names as returned by the API) |
| `errors.ts` | `AppointmentError` and its codes |
| `slots.ts` | Pure slot generation and working-hours checks; ported to `server-api/app/services/appointment_slots.py` (keep both in step) |
| `mockData.ts` | Fictional seed data for demo mode, computed relative to today |
| `mockStore.ts` | Demo-mode state and `localStorage` persistence |
| `appointmentsService.ts` | Async functions for the UI: real API or demo data |
