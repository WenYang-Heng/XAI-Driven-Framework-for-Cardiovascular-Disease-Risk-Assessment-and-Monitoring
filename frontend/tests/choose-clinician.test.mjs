import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';

// Use Vite's TS loader, without opening a port or starting the web app.
const loader = async (mock) => {
  process.env.VITE_USE_MOCK_APPOINTMENTS = mock;
  const vite = await createServer({
    configFile: false,
    server: { middlewareMode: true, hmr: false, ws: false, watch: null },
    optimizeDeps: { noDiscovery: true },
  });
  after(() => vite.close());
  return vite;
};
const real = await loader('false');
const demo = await loader('true');
const SERVICE = '/src/lib/appointments/appointmentsService.ts';
const service = await real.ssrLoadModule(SERVICE);
const demoService = await demo.ssrLoadModule(SERVICE);
const load = async (path) => real.ssrLoadModule(`/src/pages/patient/${path}`);
const { ClinicianOptions, NoDoctorCard } = await load('appointments/components/ChooseClinician.tsx');
const { UpcomingAppointments } = await load('appointments/components/UpcomingAppointments.tsx');
const { ConfirmStep } = await load('appointments/components/ConfirmStep.tsx');
const { requestReview } = await load('action-plan/actionPlanApi.ts');

const clinician = (id, name, extra = {}) => ({
  doctor: { doctor_id: id, full_name: name, specialty: '', clinic_name: '', clinic_address: '', timezone: 'Asia/Kuala_Lumpur', ...extra },
  policy: { slot_minutes: 30, booking_window_days: 60, cancel_cutoff_hours: 24, min_notice_minutes: 120 },
});
const AINA = clinician('d1', 'Dr. Aina Test', { specialty: 'Cardiologist', clinic_name: 'Test Heart Clinic' });
const BEN = clinician('d2', 'Dr. Ben Test');
const render = (component, props) => renderToStaticMarkup(createElement(component, props));

/** Answers every request with `body` and records what was sent. */
async function recording(body, run, status = 200) {
  const sent = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, init) => {
    sent.push({ url: new URL(url, 'http://test'), body: init?.body ? JSON.parse(init.body) : null });
    return new Response(JSON.stringify(body), { status });
  };
  try {
    return { result: await run(), sent };
  } finally {
    globalThis.fetch = original;
  }
}

test('a patient who has not chosen yet has no doctor', async () => {
  const { result } = await recording({ success: true, doctor: null, policy: null }, () => service.getMyDoctor('p1'));
  assert.equal(result, null);
});

test('the chosen clinician is sent with the times request and the booking', async () => {
  const times = await recording({ days: [], first_available: null }, () => service.getAvailability('p1', 'a', 'b', 'd2'));
  assert.equal(times.sent[0].url.searchParams.get('doctor_id'), 'd2');
  const own = await recording({ days: [], first_available: null }, () => service.getAvailability('p1', 'a', 'b'));
  assert.equal(own.sent[0].url.searchParams.has('doctor_id'), false);
  const booking = await recording({ appointment: {}, reminders: [] }, () =>
    service.bookAppointment('p1', { doctor_id: 'd2', starts_at: '2027-01-04T01:00:00Z', reason: 'Review' }));
  assert.equal(booking.sent[0].body.doctor_id, 'd2');
});

test('a review request carries the choice, and shows why it was refused', async () => {
  const { sent } = await recording({ action_plan: {} }, () => requestReview('plan', 'd2'));
  assert.deepEqual(sent[0].body, { doctor_id: 'd2' });
  await assert.rejects(
    recording({ detail: "This clinician isn't taking new patients. Please choose another." }, () => requestReview('plan', 'd2'), 409),
    /isn't taking new patients/,
  );
});

test('demo mode asks for a choice too, then keeps it', async () => {
  assert.equal(await demoService.getMyDoctor('new-patient'), null);
  const options = await demoService.listCliniciansToChoose('new-patient');
  assert.equal(options.length, 2);
  const second = options[1].doctor.doctor_id;
  const from = new Date().toISOString();
  const to = new Date(Date.now() + 14 * 86_400_000).toISOString();
  await assert.rejects(demoService.getAvailability('new-patient', from, to), /Choose a clinician first/);
  const { first_available } = await demoService.getAvailability('new-patient', from, to, second);
  await demoService.bookAppointment('new-patient', { doctor_id: second, starts_at: first_available.starts_at, reason: 'Review' });
  assert.equal((await demoService.getMyDoctor('new-patient')).doctor.doctor_id, second);
});

test('each clinician is an option with their details, and none is picked for the patient', () => {
  const html = render(ClinicianOptions, { clinicians: [AINA, BEN], selectedId: null, onSelect() {} });
  assert.equal(html.match(/type="radio"/g).length, 2);
  assert.doesNotMatch(html, /checked/);
  assert.match(html, /Dr\. Aina Test/);
  assert.match(html, /Cardiologist/);
  assert.match(html, /Test Heart Clinic/);
  assert.match(html, /Clinic to be confirmed/); // Dr. Ben has not added one
});

test('before a choice the page invites one instead of naming a doctor', () => {
  const html = render(NoDoctorCard, { onChoose() {} });
  assert.match(html, /Choose your clinician/);
  assert.doesNotMatch(html, /Your doctor/);
});

test('the overview works before a doctor is chosen', () => {
  const props = { doctor: null, cutoffHours: null, onReschedule() {}, onCancel() {} };
  assert.match(render(UpcomingAppointments, { ...props, appointments: [] }), /No upcoming appointments/);
  // An administrator can remove the doctor while a session is still booked.
  const start = new Date(Date.now() + 3 * 86_400_000);
  const booked = {
    appointment_id: 'a1', doctor_id: 'd1', patient_id: 'p1', starts_at: start.toISOString(),
    ends_at: new Date(start.getTime() + 1_800_000).toISOString(), status: 'scheduled', reason: 'Review',
  };
  const html = render(UpcomingAppointments, { ...props, appointments: [booked] });
  assert.match(html, /Cancel/);
  assert.doesNotMatch(html, /Reschedule|undefined|null/);
});

test('the last step says a first booking settles the doctor', () => {
  const props = {
    myDoctor: BEN, details: { reason: 'Review', patient_notes: '' }, submitting: false, error: null,
    slot: { starts_at: '2027-01-04T01:00:00Z', ends_at: '2027-01-04T01:30:00Z' },
    reminderPrefs: { offsets: [], email: false }, onReminderPrefsChange() {}, onBack() {}, onCancel() {}, onConfirm() {},
  };
  assert.match(render(ConfirmStep, { ...props, firstBooking: true }), /Dr\. Ben Test becomes your doctor/);
  assert.doesNotMatch(render(ConfirmStep, { ...props, firstBooking: false }), /becomes your doctor/);
});
