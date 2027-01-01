// The plan's questions: heart disease and stroke come from the check-in, and the time question says what it is for.
// Needs a fresh qa_server.py (QA_PORT, default 8010), server-ml on 8001, vite on 5173.
const path = require("path"), fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const SHOTS = path.join(__dirname, "shots"); fs.mkdirSync(SHOTS, { recursive: true });
const PORT = process.env.QA_PORT || 8010, API = `http://localhost:${PORT}`, P = "test.patient@cardioxai.test";
const pw = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((l) => l.includes(P)).trim().split(/\s+/)[2];
const BODY = { risk_model: "tehran_network", user_id: "795826f1-d45f-4459-bc04-367b176fbd01", age: 48, sex: "female", height_cm: 160, weight: 62, systolic_bp: 126, diastolic_bp: 80, bp_medication: "no", total_cholesterol: 210, hdl_cholesterol: 50, fasting_glucose: 95, diabetes_history: "no", earlier_heart_disease: "no", earlier_stroke: "no", smoking_status: "no", activity_level: "low", alcohol_intake: "no" };
let failed = 0; const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : " -> " + JSON.stringify(detail).slice(0, 900)}`); };
(async () => {
  const headers = await jsonHeaders(P, pw), browser = await chromium.launch();
  for (const [stroke, width] of [["no", 1440], ["yes", 375]]) {
    const saved = await fetch(`${API}/api/patient-assessments`, { method: "POST", headers, body: JSON.stringify({ ...BODY, earlier_stroke: stroke }) }); if (!saved.ok) throw new Error(`save ${saved.status} ${await saved.text()}`);
    const context = await browser.newContext({ viewport: { width, height: 950 } });
    await context.route("http://localhost:8000/**", (r) => r.continue({ url: r.request().url().replace("localhost:8000", `localhost:${PORT}`) }));
    const p = await context.newPage(); p.setDefaultTimeout(10000);
    await p.goto("http://localhost:5173/"); await p.fill('input[type="email"]', P); await p.locator('input[type="password"]').first().fill(pw); await p.locator('button[type="submit"]').click();
    await p.getByRole("button", { name: /^Action Plan/ }).locator("visible=true").first().click(); await p.waitForTimeout(900);
    await p.getByRole("button", { name: "Create plan" }).or(p.getByRole("button", { name: "New plan" })).first().click();
    const dialog = p.getByRole("dialog"), next = () => dialog.getByRole("button", { name: "Continue" }).click();
    check(`${width}: the time question says it is about exercise`, /How long can you exercise/.test(await dialog.innerText())); await p.waitForTimeout(700); await p.screenshot({ path: path.join(SHOTS, `plan-q-time-${width}.png`) });
    for (let i = 0; i < 4; i += 1) await next();
    const text = await dialog.innerText();
    check(`${width}: heart disease and stroke are not asked, the check-in's answer is shown`, !/Known heart disease/.test(text) && (stroke === "yes" ? /you have had heart disease or a stroke/ : /no earlier heart disease or stroke/).test(text), text);
    await p.waitForTimeout(700); await p.screenshot({ path: path.join(SHOTS, `plan-q-safety-${width}.png`) });
    const groups = dialog.getByRole("radiogroup"); check(`${width}: five safety questions and the medicine one`, (await groups.count()) === 6, await groups.count());
    for (let i = 0; i < 5; i += 1) await groups.nth(i).getByRole("radio", { name: "No" }).click();
    await next();
    const [response] = await Promise.all([p.waitForResponse((r) => /action-plans\/generate/.test(r.url()) && r.request().method() === "POST"), dialog.getByRole("button", { name: /Create (new )?plan/ }).click()]);
    const plan = (await response.json()).action_plan;
    check(`${width}: the saved plan uses the check-in's answer`, plan.preferences.screening.heart_disease_or_stroke === (stroke === "yes") && plan.constraints.exercise.restricted === (stroke === "yes"), [plan.preferences, plan.constraints.exercise]);
    await context.close();
  }
  // A warning sign (chest pain): no exercise, and "see a doctor" first.
  const saved = await fetch(`${API}/api/patient-assessments`, { method: "POST", headers, body: JSON.stringify(BODY) }); const body = await saved.json(), id = body.assessment?.assessment_id ?? body.assessment_id;
  const screening = { chest_pain: true, fainting: false, breathlessness: false, palpitations: false, heart_disease_or_stroke: false, advised_no_exercise: false };
  const made = await fetch(`${API}/api/action-plans/generate`, { method: "POST", headers, body: JSON.stringify({ assessment_id: id, user_id: BODY.user_id, regenerate: true, preferences: { time_per_day: "15-20", main_barriers: ["busy"], readiness: "somewhat_ready", diets: [], screening } }) });
  check("warning sign: a plan is made", made.ok, made.status);
  for (const width of [1440, 375]) {
    const context = await browser.newContext({ viewport: { width, height: 950 } });
    await context.route("http://localhost:8000/**", (r) => r.continue({ url: r.request().url().replace("localhost:8000", `localhost:${PORT}`) }));
    const p = await context.newPage(); p.setDefaultTimeout(10000);
    await p.goto("http://localhost:5173/"); await p.fill('input[type="email"]', P); await p.locator('input[type="password"]').first().fill(pw); await p.locator('button[type="submit"]').click();
    await p.getByRole("button", { name: /^Action Plan/ }).locator("visible=true").first().click(); await p.locator("article").first().waitFor(); await p.waitForTimeout(800);
    const cards = await p.locator("article").allInnerTexts(), page = await p.locator("main").innerText();
    check(`warning sign ${width}: see a doctor comes first`, /See a doctor before you exercise/.test(cards[0]), cards[0]);
    check(`warning sign ${width}: no card asks for exercise`, !cards.slice(1).some((c) => /walk|strength|stretch|jog|stairs/i.test(c)), cards);
    check(`warning sign ${width}: the page says why, with 999`, /no exercise until a doctor has checked you/.test(page) && !/min exercise/.test(page) && /999/.test(page) && !/light activity/i.test(page), page.slice(0, 900));
    await p.screenshot({ path: path.join(SHOTS, `plan-warning-${width}.png`), fullPage: true }); await context.close();
  }
  await browser.close(); console.log(failed ? `${failed} FAILED` : "ALL PASS"); process.exit(failed ? 1 : 0);
})().catch((e) => { console.log("STOPPED", e.message); process.exit(1); });
