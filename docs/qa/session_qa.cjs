// Sign-in and ownership QA for assessments, reminders and the chatbot, for patient and clinician accounts.
// Needs: docs/qa/qa_server.py on 8010 (in memory, no email), server-ml on 8001, vite on 5173.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const API = `http://localhost:${process.env.QA_PORT || 8010}`, PATIENT = "test.patient@cardioxai.test", DOCTOR = "test.clinician@cardioxai.test";
const USER_ID = "795826f1-d45f-4459-bc04-367b176fbd01", OTHER = "00000000-0000-0000-0000-00000000beef";
const lines = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/);
const password = (email) => lines.find((line) => line.includes(email)).trim().split(/\s+/)[2];
const BASE = { user_id: USER_ID, age: 62, sex: "male", height_cm: 170, weight: 82, bp_input_type: "exact", systolic_bp: 130, diastolic_bp: 85,
  cholesterol_input_type: "exact", total_cholesterol: 240, glucose_category: "normal", diabetes_history: "no", smoking_status: "yes",
  cigarettes_per_day: "10_or_more", diagnosed_hypertension: "yes", activity_level: "low", alcohol_intake: "no" };
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 500)}`); };

async function open(browser, email) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 950 } });
  const calls = []; const state = { expired: false };
  await context.route("http://localhost:8000/**", (route) => state.expired
    ? route.fulfill({ status: 401, contentType: "application/json", body: '{"detail":"Your session has expired."}' })
    : route.continue({ url: route.request().url().replace("localhost:8000", `localhost:${process.env.QA_PORT || 8010}`) }));
  // While "expired", the refresh fails too, as it does for a revoked session.
  await context.route("**/auth/v1/token?grant_type=refresh_token", (route) => state.expired ? route.fulfill({ status: 400, contentType: "application/json", body: '{"error":"invalid_grant"}' }) : route.continue());
  const page = await context.newPage(); page.setDefaultTimeout(12000);
  page.on("request", (r) => { if (/localhost:80\d\d\/api/.test(r.url())) calls.push({ method: r.method(), url: r.url(), auth: Boolean(r.headers().authorization) }); });
  const errors = []; page.on("pageerror", (e) => errors.push(e.message));
  const bad = []; page.on("response", (r) => { if (!state.expired && [401, 403, 500].includes(r.status()) && /\/api\//.test(r.url())) bad.push(`${r.status()} ${r.url()}`); });
  await page.goto("http://localhost:5173/");
  await page.fill('input[type="email"]', email);
  await page.locator('input[type="password"]').first().fill(password(email));
  await page.locator('button[type="submit"]').click();
  return { context, page, calls, state, errors, bad };
}

(async () => {
  const headers = await jsonHeaders(PATIENT, password(PATIENT));
  const api = (method, url, body, h = headers) => fetch(API + url, { method, headers: h, body: body && JSON.stringify(body) });
  const plain = { "Content-Type": "application/json" };
  check("signed-out history refused", (await api("GET", `/api/patient-assessments/history/${USER_ID}`, null, plain)).status === 401);
  check("another account refused", (await api("GET", `/api/reminders/${OTHER}`)).status === 403);
  for (const weight of [82, 80]) check(`assessment saved (${weight} kg)`, (await api("POST", "/api/patient-assessments", { ...BASE, weight })).status === 200);

  const browser = await chromium.launch();
  try {
    const { page, calls, state, errors, bad, context } = await open(browser, PATIENT);
    await page.getByLabel("Open Virtual Care Navigator").waitFor();
    await page.waitForTimeout(1500);
    const nav = (name) => page.locator("aside, nav").getByRole("button", { name }).first().click();
    await nav(/^Risk Explorer/); await page.getByText(/in 100/).first().waitFor();
    check("Risk Explorer shows the saved result", true);
    check("best achievable still scored", await page.getByText(/best you could reach/i).first().waitFor().then(() => true, () => false));

    // Reminders through the app's own client, then the page.
    const make = await api("POST", "/api/reminders", { user_id: USER_ID, title: "QA evening walk", reminder_time: new Date(Date.now() + 86400000).toISOString(), email_enabled: false });
    check("reminder created", make.status === 200, await make.clone().text());
    await page.reload(); await page.getByLabel("Open Virtual Care Navigator").waitFor(); await nav(/^Reminders/);
    check("reminder listed on the page", await page.getByText("QA evening walk").first().waitFor().then(() => true, () => false));

    await page.getByLabel("Open Virtual Care Navigator").click();
    const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" });
    const ask = async (text) => { await drawer.getByLabel("Message the Virtual Care Navigator").fill(text); await drawer.getByLabel("Send message").click(); await page.waitForTimeout(400); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]')); };
    await ask("What if I quit smoking?");
    check("signed-in what-if card", await drawer.getByRole("article", { name: "What-if result" }).first().waitFor().then(() => true, () => false));
    const own = calls.filter((c) => /patient-assessments(?!\/simulate)|\/reminders/.test(c.url));
    check("every assessment and reminder call carries the session", own.length > 0 && own.every((c) => c.auth), own.filter((c) => !c.auth));
    check("no refused calls while signed in", bad.length === 0, bad);

    state.expired = true; calls.length = 0;
    await ask("What if I lose 5 kg?");
    check("expired chat asks to sign in", await drawer.getByText("Your session has expired. Please sign in again.").first().waitFor().then(() => true, () => false));
    const chat = calls.filter((c) => /\/chatbot\//.test(c.url));
    check("question never re-sent without the session", chat.length >= 1 && chat.every((c) => c.auth), chat);
    check("no page errors (patient)", errors.length === 0, errors);
    await context.close();

    const doctor = await open(browser, DOCTOR);
    await doctor.page.waitForFunction(() => !document.querySelector('input[type="password"]'));
    await doctor.page.waitForTimeout(2500);
    const seen = [];
    for (const route of ["/", "/patients", "/schedule", "/reviews"]) {
      await doctor.page.goto(`http://localhost:5173${route}`);
      // Wait for content, not for a fixed time: a slow machine still shows "Loading" after a second or two.
      const loaded = await doctor.page.waitForFunction(() => document.body.innerText.length > 150 && !/^\s*Loading/.test(document.body.innerText), null, { timeout: 12000 }).then(() => true, () => false);
      seen.push(loaded ? "ok" : `${route}: ${(await doctor.page.locator("body").innerText()).slice(0, 80)}`);
    }
    check("clinician pages load", seen.every((state) => state === "ok"), seen);
    check("no refused calls or page errors (clinician)", doctor.bad.length === 0 && doctor.errors.length === 0, [doctor.bad, doctor.errors]);
    const doctorCalls = doctor.calls.filter((c) => /patient-assessments|\/reminders/.test(c.url));
    check("clinician pages do not use the patient routes", doctorCalls.length === 0, doctorCalls);
  } finally { await browser.close(); }
  console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})().catch((error) => { console.error("ABORTED", error.message.slice(0, 600)); process.exit(1); });
