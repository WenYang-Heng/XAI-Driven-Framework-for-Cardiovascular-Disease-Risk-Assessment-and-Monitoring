// The chat answers from the saved plan, reminders and check-ins, on every page, and sends the AI only what a question needs.
// Needs: a FRESH docs/qa/qa_server.py on 8010 or QA_PORT (in memory, fake AI), server-ml on 8001, vite on 5173.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const SHOTS = path.join(__dirname, "shots"); fs.mkdirSync(SHOTS, { recursive: true });
const HOST = `localhost:${process.env.QA_PORT || 8010}`, PATIENT = "test.patient@cardioxai.test";
const password = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((line) => line.includes(PATIENT)).trim().split(/\s+/)[2];
const BASE = { user_id: "795826f1-d45f-4459-bc04-367b176fbd01", age: 62, sex: "male", height_cm: 170, weight: 82, bp_input_type: "exact", systolic_bp: 150, diastolic_bp: 92,
  cholesterol_input_type: "exact", total_cholesterol: 240, glucose_category: "normal", diabetes_history: "no", smoking_status: "yes",
  cigarettes_per_day: "10_or_more", diagnosed_hypertension: "yes", activity_level: "low", alcohol_intake: "no" };
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 700)}`); };
const qa = (route) => fetch(`http://${HOST}/qa/${route}`);
const save = async (changes) => { const r = await fetch(`http://${HOST}/api/patient-assessments`, { method: "POST", headers: await jsonHeaders(PATIENT, password), body: JSON.stringify({ ...BASE, ...changes }) }); if (!r.ok) throw new Error(`assessment ${r.status}`); return (await r.json()).prediction.risk_score; };

const post = async (route, body) => { const r = await fetch(`http://${HOST}${route}`, { method: "POST", headers: await jsonHeaders(PATIENT, password), body: JSON.stringify(body) }); if (!r.ok) throw new Error(`${route} ${r.status} ${(await r.text()).slice(0, 200)}`); return r.json(); };

(async () => {
  const browser = await chromium.launch();
  try {
    await save({ weight: 65, total_cholesterol: 180 }); await page_wait(1100);
    await save({});
    const history = await (await fetch(`http://${HOST}/api/patient-assessments/history/${BASE.user_id}`, { headers: await jsonHeaders(PATIENT, password) })).json();
    const latest = (history.items ?? history.assessments ?? history.history ?? history)[0];
    const { action_plan: plan } = await post("/api/action-plans/generate", { assessment_id: latest.assessment_id, preferences: { time_per_day: "15-20", main_barriers: ["busy"], readiness: "somewhat_ready", diets: ["halal"], screening: {} } });
    await post("/api/reminders", { user_id: BASE.user_id, title: "Private BP check", reminder_time: new Date(Date.now() + 26 * 3600e3).toISOString(), repeat_interval: "daily", email_enabled: false, notification_channel: "none", timezone: "Asia/Kuala_Lumpur" });
    await qa("chat/good");

    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
    const page = await context.newPage(); page.setDefaultTimeout(15000);
    const errors = []; page.on("pageerror", (e) => errors.push(e.message));
    let body; page.on("request", (r) => { if (/\/chatbot\//.test(r.url())) body = JSON.parse(r.postData() || "{}"); });
    await page.goto("http://localhost:5173/");
    await page.fill('input[type="email"]', PATIENT); await page.locator('input[type="password"]').first().fill(password);
    const loaded = page.waitForResponse((r) => /patient-assessments\/history/.test(r.url()));
    await page.locator('button[type="submit"]').click(); await loaded; await page.waitForTimeout(500);
    const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" });
    const ask = async (text) => {
      if (!(await drawer.isVisible())) await page.getByLabel("Open Virtual Care Navigator").click(); await drawer.waitFor();
      await drawer.getByLabel("Message the Virtual Care Navigator").fill(text); await drawer.getByLabel("Send message").click();
      await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]'));
      return (await drawer.innerText()).split(text).pop();
    };
    const heard = async () => (await qa("last-chat")).json();
    const nav = async (name) => { if (await drawer.isVisible()) await drawer.getByLabel("Close chatbot").click(); await page.locator("aside, nav").getByRole("button", { name }).first().click(); await page.waitForTimeout(400); };
    const start = await heard();

    const risk = Math.floor(latest.risk_score * 100 + 0.5);
    let text = await ask("What is my latest risk?");
    check("latest risk is the saved one", text.includes(`${risk}%`) && /Your latest check-in, on \d+ \w+ \d{4}/.test(text), text);
    text = await ask("Has my risk improved?");
    check("two check-ins are compared", /went up from \d+%.*percentage points higher/s.test(text) && /Now raising it:/.test(text), text);
    text = await ask("Show me my plan");
    check("the saved plan is listed", plan.items.every((item) => text.includes(item.title)), [text, plan.items.map((item) => item.title)]);
    let quiet = await heard(); const looked = quiet.replies - start.replies;
    await qa("chat/down"); const answers = []; // with the AI down the app names the action itself
    for (const name of [/^Risk Explorer/, /^Action Plan/, /^Reminders/, /^Appointments/]) { await nav(name); answers.push((await ask("Which action should I start with?")).split("Enter to send")[0]); }
    const firsts = answers.map((answer) => /Start with (.+?) in your action plan/.exec(answer)?.[1]);
    await qa("chat/good"); quiet = await heard();
    check("every page names the same saved action", new Set(firsts).size === 1 && plan.items.some((item) => item.title === firsts[0]), answers);
    text = await ask("What should I do today?");
    check("today uses the plan", /Today is \w+day/.test(text) && !/Private BP check/.test(text), text);
    await page.screenshot({ path: path.join(SHOTS, "records_today.png") });
    text = await ask("What reminders do I have?");
    check("reminders are listed", /1 active reminder/.test(text) && /Private BP check, repeats/.test(text), text);
    text = await ask("When is my next appointment?");
    check("no appointment is said plainly", /no upcoming appointments/.test(text), text);
    let now = await heard();
    check("none of these lookups made a request", looked === 0 && now.replies === quiet.replies, [looked, now.replies, quiet.replies]);

    await ask("What is BMI?"); now = await heard();
    const sent = JSON.stringify(now.input.slice(1));
    check("a general question sends nothing about the patient", !/Private BP|150\/|risk_score|\\"patient\\"/i.test(sent.split("trusted_knowledge")[0] + JSON.stringify(now.input.slice(2))) , sent.slice(0, 600));
    check("the page no longer sends plan items or reminders", !("reminders" in body.page_context) && !("action_items" in body.page_context) && !("risk_score" in body.page_context), body.page_context);
    text = await ask("How do I fix a flat tyre?");
    check("no app links after an unrelated question", !/Set a reminder|View Action Plan|Book a session/.test(text), text);

    await save({ systolic_bp: 215 });
    text = await ask("What should I do today?");
    check("a very high reading gets urgent guidance only", /215\/92 mmHg/.test(text) && /medical review without delay/.test(text) && !plan.items.some((item) => text.includes(item.title)), text);

    // deleting that check-in: a failure is shown, then everything goes back to the check-in before it
    await page.reload(); await page.getByLabel("Open Virtual Care Navigator").waitFor(); await page.waitForTimeout(1200);
    await nav(/^Risk Explorer/);
    const remove = async () => { await page.getByRole("button", { name: /^Delete check-in from/ }).first().click(); const gone = page.waitForResponse((r) => r.request().method() === "DELETE"); await page.getByRole("button", { name: /^(Yes, delete|Delete|Confirm)$/ }).first().click(); if ((await gone).ok()) await page.waitForResponse((r) => /patient-assessments\/history/.test(r.url()) && r.request().method() === "GET"); await page.waitForTimeout(500); };
    const risks = async () => (await page.locator("main").innerText()).match(/(\d+)%\s*\n+(?:Low|Moderate|High) risk/)?.[1];
    await page.route("**/api/patient-assessments/*", (route) => (route.request().method() === "DELETE" ? route.fulfill({ status: 500, body: "{}" }) : route.fallback()));
    await remove();
    check("a failed delete is shown", await page.getByRole("alert").filter({ hasText: "couldn't be deleted" }).count() === 1);
    await page.unroute("**/api/patient-assessments/*");
    await remove();
    check("the page goes back to the check-in before", (await risks()) === String(risk) && await page.getByRole("alert").filter({ hasText: "couldn't be deleted" }).count() === 0, await risks());
    text = await ask("What is my latest risk?");
    check("the chat goes back to it too", text.includes(`${risk}%`) && !/215/.test(text), text);
    await qa("chat/down"); text = await ask("Which action should I start with?");
    check("its saved plan is used again", plan.items.some((item) => text.includes(item.title)), text);
    await nav(/^Action Plan/); await page.locator("main").getByText(plan.items[0].title).first().waitFor({ timeout: 8000 }).catch(() => {});
    check("the Action Plan page shows it again", (await page.locator("main").innerText()).includes(plan.items[0].title));
    check("no page errors", errors.length === 0, errors);
  } finally { await browser.close(); }
  console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})().catch((error) => { console.error("ABORTED", error.message.slice(0, 700)); process.exit(1); });

function page_wait(ms) { return new Promise((done) => setTimeout(done, ms)); }
