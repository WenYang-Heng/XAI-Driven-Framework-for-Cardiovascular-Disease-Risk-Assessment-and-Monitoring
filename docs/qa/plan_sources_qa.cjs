// With QA_GENERATOR=rules on the server it also checks that a new plan uses no AI and that a swap works.
// Each action card shows its guideline in one line, with no "More". Needs a fresh qa_server.py (QA_PORT, default 8010), server-ml on 8001, vite on 5173.
const path = require("path"), fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const SHOTS = path.join(__dirname, "shots"); fs.mkdirSync(SHOTS, { recursive: true });
const PORT = process.env.QA_PORT || 8010, API = `http://localhost:${PORT}`, P = "test.patient@cardioxai.test";
const pw = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((l) => l.includes(P)).trim().split(/\s+/)[2];
const BODY = { risk_model: "tehran_network", user_id: "795826f1-d45f-4459-bc04-367b176fbd01", age: 58, sex: "male", height_cm: 170, weight: 82, systolic_bp: 130, diastolic_bp: 82, bp_medication: "no", total_cholesterol: 250, hdl_cholesterol: 42.5, fasting_glucose: 115, diabetes_history: "no", earlier_heart_disease: "no", earlier_stroke: "no", smoking_status: "yes", activity_level: "low", alcohol_intake: "no" };
let failed = 0; const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : " -> " + JSON.stringify(detail).slice(0, 700)}`); };
(async () => {
  const headers = await jsonHeaders(P, pw), post = async (url, body) => { const r = await fetch(`${API}/api/${url}`, { method: "POST", headers, body: JSON.stringify(body) }); if (!r.ok) throw new Error(`${url} ${r.status} ${await r.text()}`); return r.json(); };
  const saved = await post("patient-assessments", BODY), id = saved.assessment?.assessment_id ?? saved.assessment_id;
  const browser = await chromium.launch();
  for (const mode of ["down", "up"]) {
    await fetch(`${API}/qa/ai/${mode}`);
    const plan = (await post("action-plans/generate", { assessment_id: id, user_id: BODY.user_id, regenerate: true, preferences: { time_per_day: "15-20", main_barriers: ["busy"], readiness: mode === "up" ? "very_ready" : "somewhat_ready", diets: [] } })).action_plan;
    console.log(mode, plan.generated_by, plan.items.map((i) => `${i.title}: ${i.guideline_sources.map((s) => s.source_name).join(" + ") || "none"}`));
    for (const width of [1440, 375]) {
      const context = await browser.newContext({ viewport: { width, height: 950 } }); const log = [];
      await context.route("http://localhost:8000/**", (r) => r.continue({ url: r.request().url().replace("localhost:8000", `localhost:${PORT}`) }));
      const p = await context.newPage(); p.setDefaultTimeout(10000); p.on("pageerror", (e) => log.push(e.message));
      await p.goto("http://localhost:5173/"); await p.fill('input[type="email"]', P); await p.locator('input[type="password"]').first().fill(pw); await p.locator('button[type="submit"]').click();
      if (width < 800) { const menu = p.getByRole("button", { name: /menu/i }).first(); await p.waitForTimeout(1500); if (await menu.isVisible().catch(() => false)) await menu.click(); }
      await p.getByRole("button", { name: /^(Action )?Plan/ }).locator("visible=true").first().click(); await p.locator("article").first().waitFor(); await p.waitForTimeout(700);
      const cards = await p.locator("article").allInnerTexts(), sourced = plan.items.filter((i) => i.guideline_sources.length).length;
      check(`${mode} ${width}: every sourced card says "Based on"`, cards.filter((c) => /Based on .+\(p\.\s\d/.test(c)).length === sourced, [sourced, cards]);
      check(`${mode} ${width}: no More, no coaching steps`, !cards.some((c) => /^(More|Less)$|How to start|How to track|If it gets hard/m.test(c)) , cards);
      check(`${mode} ${width}: fits, no page errors`, (await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)) <= 0 && !log.length, log);
      await p.screenshot({ path: path.join(SHOTS, `plan-sources-${mode}-${width}.png`), fullPage: true }); await context.close();
    }
  }
  if (process.env.QA_GENERATOR === "rules") {
    await fetch(`${API}/qa/ai/up`);
    const plan = (await post("action-plans/generate", { assessment_id: id, user_id: BODY.user_id, regenerate: true, preferences: { time_per_day: "30+", main_barriers: ["cost"], readiness: "somewhat_ready", diets: [] } })).action_plan;
    const calls = (await (await fetch(`${API}/qa/ai/calls`)).json()).calls;
    check("rules: a new plan makes no AI request", calls.length === 0 && plan.generated_by === "rule_based" && plan.generation_metadata.generator === "rules", [calls, plan.generated_by]);
    const context = await browser.newContext({ viewport: { width: 1440, height: 950 } });
    await context.route("http://localhost:8000/**", (r) => r.continue({ url: r.request().url().replace("localhost:8000", `localhost:${PORT}`) }));
    const p = await context.newPage(); p.setDefaultTimeout(10000);
    await p.goto("http://localhost:5173/"); await p.fill('input[type="email"]', P); await p.locator('input[type="password"]').first().fill(pw); await p.locator('button[type="submit"]').click();
    await p.getByRole("button", { name: /^Action Plan/ }).first().click(); await p.locator("article").first().waitFor(); await p.waitForTimeout(700);
    await p.screenshot({ path: path.join(SHOTS, "plan-rules.png"), fullPage: true });
    const title = plan.items.find((i) => i.pillar === "diet" && !i.template_id).title;
    await p.getByRole("button", { name: `More options for “${title}”` }).click();
    const [response] = await Promise.all([p.waitForResponse((r) => /\/swap$/.test(r.url())), p.getByRole("menuitem", { name: "Swap for another idea" }).click()]);
    await p.waitForTimeout(600);
    check("rules: a swap replaces that card only", response.status() === 200 && (await p.getByText(title, { exact: true }).count()) === 0 && (await p.locator("article").count()) === plan.items.length, response.status());
    await context.close();
  }
  await browser.close(); console.log(failed ? `${failed} FAILED` : "ALL PASS"); process.exit(failed ? 1 : 0);
})().catch((e) => { console.log("STOPPED", e.message); process.exit(1); });
