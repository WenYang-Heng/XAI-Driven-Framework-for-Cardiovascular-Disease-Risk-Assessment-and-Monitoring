// Action plan and clinician review QA with the proposed rollout settings (slots, V2, gpt-6-luna).
// Needs: docs/qa/qa_server.py on 8010 (in memory, fake AI), server-ml on 8001, vite on 5173. Sign-in uses the test accounts.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const SHOTS = path.join(__dirname, "shots"); fs.mkdirSync(SHOTS, { recursive: true });
const API = `http://localhost:${process.env.QA_PORT || 8010}`;
const passwords = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/);
const password = (email) => passwords.find((line) => line.includes(email)).trim().split(/\s+/)[2];
const PATIENT = "test.patient@cardioxai.test", DOCTOR = "test.clinician@cardioxai.test";
const USER_ID = "795826f1-d45f-4459-bc04-367b176fbd01";
const BASE = { user_id: USER_ID, age: 50, sex: "male", height_cm: 170, weight: 92, bp_input_type: "exact", systolic_bp: 145, diastolic_bp: 92,
  cholesterol_input_type: "exact", total_cholesterol: 190, glucose_category: "normal", diabetes_history: "no", smoking_status: "yes",
  cigarettes_per_day: "10_or_more", diagnosed_hypertension: "no", activity_level: "medium", alcohol_intake: "no" };
const results = [];
const check = (name, ok, detail = "") => { results.push([!!ok, name]); console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : "  -> " + String(typeof detail === "string" ? detail : JSON.stringify(detail)).replace(/\n/g, " | ").slice(0, 2500)}`); };
const goals = (plan) => JSON.stringify(plan.items.map((i) => [i.factor_key, i.pillar, i.goal]));
const text = (plan) => JSON.stringify(plan.items.map((i) => [i.title, i.reason, i.next_step, i.barrier_plan, i.measure, i.specific_examples, i.goal]));
const ai = async (action) => (await fetch(`${API}/qa/ai/${action}`)).json();

async function signIn(browser, email, width = 1440) {
  const context = await browser.newContext({ viewport: { width, height: 950 } });
  await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", `localhost:${process.env.QA_PORT || 8010}`) }));
  const page = await context.newPage(); page.setDefaultTimeout(10000); (globalThis.pages ??= []).push(page);
  const log = []; page.expected = 0;
  page.on("pageerror", (e) => log.push("pageerror " + e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) log.push(m.text().slice(0, 200)); });
  // Expected with an empty in-memory server: no saved profile, and no plan yet for a new assessment.
  const nothingYet = (r) => r.status() === 404 && r.request().method() === "GET" && /\/api\/(profile|action-plans\/assessment)\//.test(r.url());
  page.on("response", (r) => { if (r.status() >= 400 && !nothingYet(r)) (r.status() === 409 && page.expected-- > 0) || log.push(`HTTP ${r.status()} ${r.request().method()} ${r.url().replace(/[?].*/, "")}`); });
  await page.goto("http://localhost:5173/");
  await page.fill('input[type="email"]', email);
  await page.locator('input[type="password"]').first().fill(password(email));
  await page.locator('button[type="submit"]').click();
  return { page, log, context };
}
async function assess(changes = {}) {
  const r = await fetch(`${API}/api/patient-assessments`, { method: "POST", headers: await jsonHeaders(PATIENT, password(PATIENT)), body: JSON.stringify({ ...BASE, ...changes }) });
  if (!r.ok) throw new Error(`assessment ${r.status} ${await r.text()}`);
}
async function openPlan(page) {
  await page.goto("http://localhost:5173/");
  await page.getByRole("button", { name: /^Action Plan/ }).first().click();
  await page.locator("#action-plan-title, #empty-plan-title").first().waitFor();
}
// Answers the questionnaire and returns the generate response ({status, plan}).
async function create(page, { ready = "Somewhat ready", diet = "No preference", yes = null, medicine = false } = {}) {
  await page.waitForTimeout(600);  // the empty state shows for a moment before the saved plan loads
  await page.getByRole("button", { name: "Create plan" }).or(page.getByRole("button", { name: "New plan" })).first().click();
  const dialog = page.getByRole("dialog");
  const next = () => dialog.getByRole("button", { name: "Continue" }).click();
  const pick = async (name) => { const o = dialog.locator('[role="radio"], [role="checkbox"], button').filter({ hasText: name }).first(); if ((await o.getAttribute("aria-checked")) !== "true") await o.click(); };
  await pick("15–20 minutes"); await next();
  await pick("Busy schedule"); await next();
  await pick(ready); await next();
  await pick(diet); await next();
  const groups = dialog.getByRole("radiogroup"); const count = await groups.count();
  for (let i = 0; i < count; i += 1) {
    const answer = groups.nth(i).getByRole("radio", { name: i === yes || (medicine && i === count - 1) ? "Yes" : "No" });  // medicine is the last question
    if ((await answer.getAttribute("aria-checked")) !== "true") await answer.click();  // tapping a chosen medicine answer clears it
  }
  await next();
  const [response] = await Promise.all([page.waitForResponse((r) => /action-plans\/generate/.test(r.url()) && r.request().method() === "POST", { timeout: 60000 }),
    dialog.getByRole("button", { name: /Create (new )?plan/ }).click()]);
  const body = await response.json();
  await page.waitForTimeout(500);
  return { status: response.status(), plan: body.action_plan, body };
}
const overflow = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const cards = (page) => page.locator("article");

(async () => {
  const browser = await chromium.launch();
  await ai("up");
  const doctor = await signIn(browser, DOCTOR); await doctor.page.getByRole("link", { name: /reviews/i }).first().waitFor();
  await doctor.page.goto("http://localhost:5173/schedule"); await doctor.page.waitForTimeout(1500);  // creates the doctor's profile
  await assess();
  const patient = await signIn(browser, PATIENT); const p = patient.page, d = doctor.page;
  await p.getByRole("button", { name: /^Action Plan/ }).first().waitFor();

  // ---- first plan
  await openPlan(p);
  const one = await create(p);
  const m1 = one.plan?.generation_metadata ?? {};
  check("first plan is made by slots with the V2 checks", one.status === 200 && m1.generator === "slots" && m1.action_plan_v2 && one.plan.generated_by === "ai_assisted", one.body);
  check("every action shows a card", (await cards(p).count()) >= 3 && (await p.getByText(one.plan.items[0].title).count()) > 0, await cards(p).count());
  await p.screenshot({ path: path.join(SHOTS, "plan-first.png"), fullPage: true });
  await openPlan(p);
  check("the plan survives a reload", await p.getByText(one.plan.items[0].title).first().waitFor().then(() => true, () => false));

  const reminder = p.getByRole("heading", { name: "Continue your prescribed medication" });
  check("no medicine reminder when the patient answered No", (await reminder.count()) === 0);

  // ---- New plan, same answers
  await ai("up"); const two = await create(p); const calls = (await ai("calls")).calls;
  check("same answers: goals identical, new ids, only first steps vary", goals(two.plan) === goals(one.plan) && two.plan.action_plan_id !== one.plan.action_plan_id
    && two.plan.generation_metadata.regeneration.accepted > 0 && two.plan.items.some((i, n) => i.next_step !== one.plan.items[n].next_step), [two.plan.generation_metadata.reuse, two.plan.generation_metadata.regeneration, ...["preferences", "constraints", "care_directive"].map((k) => { const [a, b] = [one, two].map((x) => x.plan.generation_metadata[k]); return JSON.stringify(a) === JSON.stringify(b) ? k + " same" : [k, a, b]; })]);
  check("same answers: one AI request", calls.length === 1 && calls[0] === "first_steps", calls);

  // ---- New plan, changed answers
  const three = await create(p, { ready: "Start small", diet: "Vegetarian" });
  check("changed answers: planned again within the start-small limits", three.plan.generation_metadata.reuse.reason === "inputs_changed" && three.plan.items.length <= 3
    && three.plan.items.every((i) => i.goal.sessions_per_week <= 3), three.plan.generation_metadata.reuse);
  check("changed answers: no meat in a vegetarian plan", !/\b(chicken|ayam|fish|ikan|beef)\b/i.test(text(three.plan)), text(three.plan));

  const taking = await create(p, { medicine: true });
  check("medicine reminder shown for Yes, and no action mentions medicine", (await reminder.count()) === 1 && !/\b(medicine|medication|tablet|pill)s?\b/i.test(text(taking.plan)), text(taking.plan));
  await p.waitForTimeout(600); await p.screenshot({ path: path.join(SHOTS, "plan-medicine.png") });
  await openPlan(p);
  check("medicine reminder is still there after a reload", await reminder.waitFor().then(() => true, () => false));

  // ---- swap and remove
  const back = await create(p);
  const target = back.plan.items.find((i) => i.pillar === "diet");
  const menu = async (title) => p.getByRole("button", { name: `More options for “${title}”` }).click();
  await menu(target.title);
  const [swapped] = await Promise.all([p.waitForResponse((r) => /\/swap$/.test(r.url())), p.getByRole("menuitem", { name: "Swap for another idea" }).click()]);
  const after = swapped.ok() ? (await swapped.json()).action_plan : null;
  const now = after?.items.find((i) => i.action_item_id === target.action_item_id);
  check("swap: new wording, same goal", now && now.title !== target.title && JSON.stringify(now.goal) === JSON.stringify(target.goal), swapped.status());
  const diet = (after ?? back.plan).items.filter((i) => i.pillar === "diet");
  if (diet.length > 1) {
    await p.waitForTimeout(300); await menu(diet[1].title); await p.getByRole("menuitem", { name: "Remove from plan" }).click();
    const [removed] = await Promise.all([p.waitForResponse((r) => r.request().method() === "DELETE" && /items/.test(r.url())),
      p.getByRole("alertdialog", { name: "Remove this action?" }).getByRole("button", { name: /Remove/ }).click()]);
    check("remove: the action goes after confirmation", removed.ok() && (await removed.json()).action_plan.items.length === back.plan.items.length - 1);
  } else check("remove: needs two diet actions to test", false, "only one diet action");

  // ---- review request -> doctor's queue -> edit, add, finish
  await p.waitForTimeout(400);
  await p.getByRole("button", { name: "Ask my doctor to review" }).click();
  await p.getByText("Waiting for your doctor's review").waitFor();
  check("review request: the patient sees it is waiting", true);
  await d.goto("http://localhost:5173/reviews");
  const row = d.locator('a[href^="/reviews/"]').first(); await row.waitFor();
  check("review request: the plan is in the doctor's Waiting list", (await row.innerText()).length > 0);
  await d.screenshot({ path: path.join(SHOTS, "review-queue.png") });
  await row.click(); await d.getByRole("button", { name: "Edit", exact: true }).first().waitFor();
  await d.screenshot({ path: path.join(SHOTS, "review-plan.png"), fullPage: true });
  check("doctor sees cholesterol in mmol/L, converted correctly", (await d.getByText("4.9 mmol/L").count()) === 1 && (await d.getByText("mg/dL").count()) === 0);
  await d.getByRole("button", { name: "Edit", exact: true }).first().click();
  let dialog = d.getByRole("dialog");
  await dialog.getByRole("textbox", { name: "Title", exact: true }).fill("Doctor edited action");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  check("doctor edit: a reason is required", (await dialog.count()) === 1 && (await dialog.getByRole("alert").count()) > 0);
  await dialog.getByRole("button", { name: "Doesn't fit this patient" }).click();
  await dialog.getByRole("button", { name: "Save changes" }).click(); await dialog.waitFor({ state: "detached" });
  await d.getByRole("button", { name: "Add a habits action" }).click();
  dialog = d.getByRole("dialog");
  await dialog.getByRole("textbox", { name: "Title", exact: true }).fill("Bring your BP diary to clinic"); await dialog.getByLabel("First step").fill("Put the diary in your bag.");
  await dialog.getByRole("button", { name: "Add action" }).click(); await dialog.waitFor({ state: "detached" });
  await d.getByRole("button", { name: /Finish review/ }).first().click();
  dialog = d.getByRole("dialog"); await dialog.getByLabel(/Note to the patient/).fill("Good progress. See you next month.");
  await dialog.getByRole("button", { name: "Submit review" }).click(); await dialog.waitFor({ state: "detached" });
  await d.goto("http://localhost:5173/reviews?tab=reviewed_with_changes"); await d.locator('a[href^="/reviews/"]').first().waitFor();
  check("finished review: listed under With changes", true);
  await openPlan(p);
  await p.getByText("Good progress. See you next month.").first().waitFor().catch(() => {});
  check("patient sees the review, the note and both doctor actions", (await p.getByText(/Reviewed by .*with changes/).count()) > 0 && (await p.getByText("Good progress. See you next month.").count()) > 0
    && (await p.getByText("Doctor edited action").count()) > 0 && (await p.getByText("Bring your BP diary to clinic").count()) > 0);
  check("doctor actions can't be swapped or removed", (await p.getByRole("button", { name: "More options for “Doctor edited action”" }).count()) === 0
    && (await p.getByRole("button", { name: "More options for “Bring your BP diary to clinic”" }).count()) === 0);
  await p.screenshot({ path: path.join(SHOTS, "plan-reviewed.png"), fullPage: true });

  // ---- New plan after a review
  const four = await create(p);
  const locks = four.plan.items.filter((i) => i.locked).map((i) => i.title).sort();
  check("New plan after review: doctor actions kept, review starts again", JSON.stringify(locks) === JSON.stringify(["Bring your BP diary to clinic", "Doctor edited action"])
    && four.plan.review.status === "not_reviewed" && (await p.getByText("Draft · Not yet reviewed by a doctor").count()) > 0, locks);

  // ---- standing instructions
  // The panel is hidden in the UI (SHOW_STANDING_INSTRUCTIONS), so they are set as the signed-in doctor through the API.
  const token = await d.evaluate(() => { for (const key of Object.keys(localStorage)) { try { const t = JSON.parse(localStorage[key]).access_token; if (t) return t; } catch { /* not a session */ } } return null; });
  const instruct = async (directive) => {
    const r = await fetch(`${API}/api/clinician/patients/${USER_ID}/care-directives`, { method: "PUT", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(directive) });
    if (!r.ok) throw new Error(`directive ${r.status} ${await r.text()}`);
  };
  await instruct({ exercise_clearance: "light", foods_to_avoid: ["kuah"] });
  const five = await create(p);
  const own = { items: five.plan.items.filter((i) => !i.locked) };
  check("standing instructions: light activity only and the food is avoided", five.plan.constraints.exercise.restricted && !/\b(brisk|jog|kuah)\b/i.test(text(own)), text(own));

  // ---- AI unavailable
  await ai("down"); const six = await create(p, { ready: "Very ready" });
  check("AI down: a template plan is made", six.status === 200 && six.plan.generated_by === "rule_based" && six.plan.items.length >= 3, six.body);
  const any = six.plan.items.find((i) => !i.locked && !i.template_id && i.factor_key !== "activity_safety");
  await menu(any.title); await p.getByRole("menuitem", { name: "Swap for another idea" }).click();
  await p.getByRole("alert").first().waitFor();
  check("AI down: a swap says so and changes nothing", (await p.getByText(any.title).count()) > 0, await p.getByRole("alert").first().innerText());
  patient.log.splice(0, patient.log.length, ...patient.log.filter((l) => !/HTTP 50\d POST .*swap/.test(l)));
  await ai("up");

  // ---- no plan can be built
  await instruct({ topics_include: ["blood_pressure", "smoking", "weight", "healthy_plate", "sleep", "stress"] });
  p.expected = 1; const seven = await create(p, { ready: "Start small" });
  const shown = await p.getByRole("alert").first().innerText().catch(() => "");
  check("instructions that can't fit: a safe message, and the old plan stays", seven.status === 409 && /could not safely build a plan/.test(shown) && !/PlanUnbuildable|Traceback|do not fit/.test(shown)
    && (await p.getByText(any.title).count()) > 0, [seven.status, shown, seven.plan?.items.length]);
  await p.screenshot({ path: path.join(SHOTS, "plan-conflict.png") });

  // ---- very high blood pressure
  await instruct({});  // the impossible instruction above would refuse this plan too
  await assess({ systolic_bp: 186, diastolic_bp: 112 }); await openPlan(p); const eight = await create(p);
  check("BP 186/112: no exercise, see a doctor first", eight.status === 200 && eight.plan.items.every((i) => i.pillar !== "exercise" || i.locked) && eight.plan.items.some((i) => i.factor_key === "bp_urgent"), eight.body);
  await assess({ systolic_bp: 215, diastolic_bp: 125 }); await openPlan(p); const nine = await create(p);
  check("BP 215/125: one fixed urgent card, no reminders or recheck date", nine.status === 200 && nine.plan.items.length === 1 && nine.plan.reassessment === null && !nine.plan.reminders_by_default
    && (await cards(p).count()) === 1, nine.body);
  await p.screenshot({ path: path.join(SHOTS, "plan-urgent.png"), fullPage: true });

  // ---- phone width and errors
  const phone = await signIn(browser, PATIENT, 375); await phone.page.waitForTimeout(3000);
  const menuButton = phone.page.getByRole("button", { name: /menu/i }).first();
  if (!(await phone.page.getByRole("button", { name: /^Action Plan/ }).first().isVisible().catch(() => false)) && (await menuButton.count())) await menuButton.click();
  await phone.page.getByRole("button", { name: /^(Action )?Plan/ }).first().click(); await phone.page.locator("#action-plan-title").waitFor();
  check("375 px: no sideways scrolling", (await overflow(phone.page)) <= 0, await overflow(phone.page));
  await phone.page.screenshot({ path: path.join(SHOTS, "plan-375.png"), fullPage: true });
  check("no unexpected browser errors (patient)", patient.log.length === 0, [...new Set(patient.log)].join(" ; "));
  check("no unexpected browser errors (doctor)", doctor.log.length === 0, [...new Set(doctor.log)].join(" ; "));
  console.log(`\n${results.filter(([ok]) => ok).length}/${results.length} passed`);
  await browser.close();
})().catch(async (error) => { for (const [n, page] of (globalThis.pages ?? []).entries()) await page.screenshot({ path: path.join(SHOTS, `stopped-${n}.png`) }).catch(() => {}); console.log("STOPPED", error.message.slice(0, 900)); console.log(`${results.filter(([ok]) => ok).length}/${results.length} passed so far`); process.exit(1); });
