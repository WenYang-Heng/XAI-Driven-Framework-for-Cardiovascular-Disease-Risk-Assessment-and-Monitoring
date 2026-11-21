# Appointments (mock mode)

Doctorâ€“patient appointment booking currently runs entirely in the browser on fictional demo data. There are no database tables, migrations or `server-api` endpoints for it yet.

## Mock mode

- Controlled by `VITE_USE_MOCK_APPOINTMENTS` in `frontend/.env` (default `true`). Set it to `false` once the real API exists. Until then, every service call throws `AppointmentError("NOT_IMPLEMENTED")`.
- Demo data lives in memory and is mirrored to `localStorage` under **`cardioxai.mock.appointments.v9`**:
  - A patient can book, log out, and a doctor in the same browser sees the booking.
  - Data is per browser. Other devices and other people never see it.
  - It is reseeded when storage is empty, unreadable, or more than 7 days old, because seed dates are relative to the day they were created.
  - The **Reset demo data** button on both schedule pages restores the seed (`resetDemoData()`).
- Mapping real users onto demo data:
  - A patient with no assignment is treated as assigned to the first demo doctor, and their real name is shown on their bookings.
  - Any signed-in domain expert acts as the first demo doctor.

## Files

| File | Role |
|---|---|
| `types.ts` | Domain types with the snake_case field names a real table will use |
| `errors.ts` | `AppointmentError` and its codes (`SLOT_TAKEN`, `CANCEL_TOO_LATE`, â€¦) |
| `slots.ts` | Pure slot generation (`generateSlots`) and working-hours checks; no store access |
| `mockData.ts` | Fictional seed data, computed relative to today |
| `mockStore.ts` | In-memory state, `localStorage` persistence, `resetMockData()` |
| `appointmentsService.ts` | **The only module the UI imports.** Async functions with the future API's signatures, plus re-exported types and errors |

## Moving to a real API

`appointmentsService.ts` is the only file that needs to change:

1. Replace each `// TODO: real API` branch with an HTTP call to `server-api`. Each one notes a suggested endpoint.
2. Keep the function signatures and return shapes. Map HTTP 409 to `AppointmentError("SLOT_TAKEN")` and a cancel-cutoff rejection to `AppointmentError("CANCEL_TOO_LATE")`.
3. Remove `mockData.ts` and `mockStore.ts`.
4. Remove the `patient_name` field from `BookingInput`, which only mock mode uses.

The server must re-run slot generation when booking, because the client's slot list can be stale. `slots.ts` documents the rules to port.
