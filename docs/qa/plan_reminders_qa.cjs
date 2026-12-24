// Action plan reminders: "I forget" asks first, and a new plan removes only the old plan's own reminders.
// Needs: a FRESH docs/qa/qa_server.py on QA_PORT (in memory, fake AI, no email), server-ml on 8001, vite on 5173. Optional: WIDTH=1440 or 375.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const SHOTS = path.join(__dirname, "shots", "plan_reminders"); fs.mkdirSync(SHOTS, { recursive: true });
const HOST = `localhost:${process.env.QA_PORT || 8010}`, API = `http://${HOST}`, WIDTH = Number(process.env.WIDTH || 1440);
const PATIENT = "test.patient@cardioxai.test", USER_ID = "795826f1-d45f-4459-bc04-367b176fbd01";
const password = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((line) => line.includes(PATIENT)).trim().split(/\s+/)[2];
const BASE = { user_id: USER_ID, age: 50, sex: "male", height_cm: 170, weight: 92, bp_input_type: "exact", systolic_bp: 145, diastolic_bp: 92,
  cholesterol_input_type: "exact", total_cholesterol: 190, glucose_category: "normal", diabetes_history: "no", smoking_status: "yes",
  cigarettes_per_day: "10_or_more", diagnosed_hypertension: "no", activity_level: "medium", alcohol_intake: "no" };
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${WIDTH}: ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 900)}`); };
const call = async (url, method = "GET", body) => { const r = await fetch(API + url, { method, headers: await jsonHeaders(PATIENT, password), body: body && JSON.stringify(body) }); if (!r.ok) throw new Error(`${method} ${url} ${r.status} ${await r.text()}`); return r.json(); };
const saved = async () => (await call(`/api/reminders/${USER_ID}`)).items.filter((r) => r.status === "scheduled");
const actions = (list) => list.filter((r) => (r.linked_item || "").startsWith("action_item:"));

(async () => {
  const browser = await chromium.launch();
  try {
    await call("/api/patient-assessments", "POST", BASE);
    const remind = (title, linked_item) => call("/api/reminders", "POST", { user_id: USER_ID, title, linked_item, reminder_time: new Date(Date.now() + 86400000).toISOString(), repeat_interval: "daily", email_enabled: false });
    await remind("My own walk"); await remind("Visit", "appointment:qa-1"); await remind("Recheck", "reassessment:qa-1");
    const context = await browser.newContext({ viewport: { width: WIDTH, height: 950 } });
    await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
    const p = await context.newPage(); p.setDefaultTimeout(10000); const log = []; p.on("pageerror", (e) => log.push(e.message));
    const offer = p.getByRole("heading", { name: "Would you like reminders for these actions?" });
    const button = (name) => p.getByRole("button", { name, exact: true });
    const create = async (forget) => {
      await p.waitForTimeout(700);
      await button("Create plan").or(button("New plan")).first().click();
      const dialog = p.getByRole("dialog"), next = () => dialog.getByRole("button", { name: "Continue" }).click();
      await next();
      const box = dialog.getByRole("checkbox", { name: "I forget" });
      if (((await box.getAttribute("aria-checked")) === "true") !== forget) await box.click();
      await next(); await next(); await next();
      const groups = dialog.getByRole("radiogroup");
      for (let i = 0, n = await groups.count(); i < n - 1; i += 1) await groups.nth(i).getByRole("radio", { name: "No" }).click();
      await next();
      const [r] = await Promise.all([p.waitForResponse((x) => /action-plans\/generate/.test(x.url()) && x.request().method() === "POST", { timeout: 60000 }), dialog.getByRole("button", { name: /Create (new )?plan/ }).click()]);
      const plan = (await r.json()).action_plan; await p.locator("article").first().waitFor(); await p.waitForTimeout(900); return plan;
    };
    const belongs = (list, plan) => list.every((r) => plan.items.some((i) => r.linked_item === `action_item:${i.action_item_id}`));

    await p.goto("http://localhost:5173/"); await p.fill('input[type="email"]', PATIENT); await p.locator('input[type="password"]').first().fill(password); await p.locator('button[type="submit"]').click();
    await p.getByRole("button", { name: /^Action Plan/ }).first().waitFor();
    if (WIDTH < 1024 && !(await p.getByRole("button", { name: /^Action Plan/ }).first().isVisible())) await p.getByRole("button", { name: /menu/i }).first().click();
    await p.getByRole("button", { name: /^Action Plan/ }).first().click();

    const first = await create(true), withGoal = first.items.filter((i) => i.goal).length;
    check("I forget: asks, and nothing is created yet", await offer.isVisible() && actions(await saved()).length === 0, await saved());
    await offer.scrollIntoViewIfNeeded(); await p.screenshot({ path: path.join(SHOTS, `${WIDTH}_offer.png`) });
    check("no sideways scrolling", (await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)) <= 0);
    await button("No thanks").click(); await p.waitForTimeout(400);
    check("No thanks: question gone, nothing created", !(await offer.isVisible()) && actions(await saved()).length === 0);

    const second = await create(true);
    await button("Remind me").first().click(); await p.locator("article").getByRole("button", { name: "Save", exact: true }).click(); await p.getByRole("button", { name: /Remove reminder for/ }).first().waitFor();
    await button("Yes").click(); await p.getByText(/^Reminders set for/).waitFor(); await p.waitForTimeout(500);
    let mine = actions(await saved()); const goals = second.items.filter((i) => i.goal).length;
    check("Yes: one reminder per action, none twice", mine.length === goals && new Set(mine.map((r) => r.linked_item)).size === goals && belongs(mine, second) && !(await offer.isVisible()), mine);
    await p.screenshot({ path: path.join(SHOTS, `${WIDTH}_yes.png`) });

    const third = await create(false); let all = await saved();
    check("New plan: the old plan's reminders are gone", actions(all).length === 0 && third.action_plan_id !== second.action_plan_id, all);
    check("New plan: own, appointment and recheck reminders stay", ["My own walk", "Visit", "Recheck"].every((t) => all.some((r) => r.title === t)), all);
    check("New plan: says how many were removed", await p.getByText(`Removed ${goals} reminders for your old plan.`).isVisible());
    check("without I forget there is no question", !(await offer.isVisible()));
    await p.screenshot({ path: path.join(SHOTS, `${WIDTH}_new_plan.png`) });

    await create(true); await button("Yes").click(); await p.getByText(/^Reminders set for/).waitFor(); await p.waitForTimeout(400);
    const before = actions(await saved()).length;
    await context.route("**/action-plans/generate**", (route) => route.fulfill({ status: 503, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: '{"detail":"down"}' }));
    await p.waitForTimeout(300); await button("New plan").click();
    const dialog = p.getByRole("dialog"); for (let i = 0; i < 4; i += 1) await dialog.getByRole("button", { name: "Continue" }).click();
    const groups = dialog.getByRole("radiogroup"); for (let i = 0, n = await groups.count(); i < n - 1; i += 1) await groups.nth(i).getByRole("radio", { name: "No" }).click();
    await dialog.getByRole("button", { name: "Continue" }).click(); await dialog.getByRole("button", { name: /Create new plan/ }).click(); await p.getByRole("alert").first().waitFor();
    check("a failed new plan keeps the current reminders", before > 0 && actions(await saved()).length === before);
    await context.unroute("**/action-plans/generate**");

    await context.route("**/api/reminders/**", (route) => route.request().method() === "DELETE" ? route.fulfill({ status: 500, headers: { "Access-Control-Allow-Origin": "*" }, body: "{}" }) : route.fallback());
    await create(false);
    check("reminders that could not be removed are reported", await p.getByText(/some reminders for your old plan may still be on/).isVisible());
    await context.unroute("**/api/reminders/**");
    await create(false);
    check("the next new plan clears leftovers", actions(await saved()).length === 0, await saved());
    check("first plan had actions with goals", withGoal > 0); check("no page errors", !log.length, log);
  } catch (error) { failed += 1; console.log("FAIL stopped:", error.message.slice(0, 900)); }
  await browser.close(); console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})();
