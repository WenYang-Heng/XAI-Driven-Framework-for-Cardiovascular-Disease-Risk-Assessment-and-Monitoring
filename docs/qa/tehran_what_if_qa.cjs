// What-ifs, chat answers and the action plan on the Tehran model, by clicking. Every percentage is compared with the clinician's endpoint.
// Needs: a FRESH docs/qa/qa_server.py on QA_PORT, server-ml on 8001, vite on 5173. Fake AI, nothing is saved. Optional: WIDTH=1440 or 375.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const SHOTS = path.join(__dirname, "shots", "tehran"); fs.mkdirSync(SHOTS, { recursive: true });
const HOST = `localhost:${process.env.QA_PORT || 8010}`, WIDTH = Number(process.env.WIDTH || 1440), EMAIL = "test.patient@cardioxai.test", USER_ID = "795826f1-d45f-4459-bc04-367b176fbd01";
const password = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((l) => l.includes("test.patient@")).trim().split(/\s+/)[2];
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${WIDTH}: ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 900)}`); };
const FORM = { risk_model: "tehran_network", user_id: USER_ID, age: 58, sex: "male", height_cm: 170, weight: 82, systolic_bp: 148, diastolic_bp: 92, bp_medication: "no", total_cholesterol: 232, hdl_cholesterol: 42.5, fasting_glucose: 129.7,
  diabetes_history: "no", earlier_heart_disease: "no", earlier_stroke: "no", smoking_status: "yes", activity_level: "low", alcohol_intake: "no" };
const save = async (changes = {}) => { const r = await fetch(`http://${HOST}/api/patient-assessments`, { method: "POST", headers: await jsonHeaders(EMAIL, password), body: JSON.stringify({ ...FORM, ...changes }) }); if (!r.ok) throw new Error(`save ${r.status} ${await r.text()}`); };
const clinician = async (changes = {}) => {
  const body = { model_name: "tehran_network", sex: 1, age: 58, current_smoker: 1, bp_meds: 0, prevalent_stroke: 0, prevalent_chd: 0, diabetes: 0, tot_chol: 232, hdl: 42.5, sys_bp: 148, dia_bp: 92, glucose: 129.7, ...changes };
  return `${Math.round((await (await fetch("http://localhost:8001/predict", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json()).risk_score * 100)}%`;
};

(async () => {
  const browser = await chromium.launch(); const log = [];
  try {
    await save();
    const context = await browser.newContext({ viewport: { width: WIDTH, height: 900 }, timezoneId: "Asia/Kuala_Lumpur" });
    await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
    const p = await context.newPage(); p.setDefaultTimeout(9000);
    p.on("pageerror", (e) => log.push("pageerror " + e.message));
    p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) log.push(m.text().slice(0, 250)); });
    p.on("response", (r) => { if (r.status() >= 400 && !/api\/profile|appointments\/me\/doctor|action-plans\/assessment/.test(r.url())) log.push(`HTTP ${r.status()} ${r.url()}`); });
    await p.goto("http://localhost:5173/"); await p.fill('input[type="email"]', EMAIL); await p.locator('input[type="password"]').first().fill(password); await p.locator('button[type="submit"]').click();
    await p.getByText("Last assessed").waitFor();
    const main = () => p.locator("main").innerText(), shot = (name) => p.screenshot({ path: path.join(SHOTS, `${name}_${WIDTH}.png`) });
    const drawer = p.getByRole("dialog", { name: "Virtual Care Navigator" }), sim = drawer.getByRole("region", { name: "Lifestyle Simulator" }), cards = drawer.getByRole("article", { name: "What-if result" });
    const settled = async () => { await p.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]'), null, { timeout: 30000 }); await p.waitForTimeout(350); };
    const ask = async (text) => { await drawer.getByLabel("Message the Virtual Care Navigator").fill(text); await drawer.getByLabel("Send message").click(); await settled(); return (await drawer.innerText()).split(text).pop(); };
    const fits = async (name) => { const wide = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth); check(`${name}: no sideways scroll`, wide <= 0, wide); await shot(name); };

    // ---- from the result into the chat
    check("the result page offers to try a change, and promises no best result", /See what a change could do/.test(await main()) && !/Best you could reach/.test(await main()));
    await p.getByRole("button", { name: /Ask what if/ }).click(); await drawer.waitFor(); await p.waitForTimeout(500);
    check("only changes that fit the readings are offered", /Quit smoking/.test(await drawer.innerText()) && !/Lose 5 kg|BMI below/.test(await drawer.innerText()), await drawer.innerText());
    const now = await clinician(), quit = await clinician({ current_smoker: 0 });
    await ask("What if I quit smoking?"); let card = cards.last(); let text = await card.innerText();
    check("quitting: both figures are the clinician's", text.includes(now) && text.includes(quit) && /heart disease or a stroke/.test(text), [now, quit, text]); await fits("w1_quit");
    await card.getByRole("button", { name: /^Why/ }).click(); text = await card.innerText();
    check("the reasons know no cut-offs or points", !/cut-off(?!s,)|adds points|null/.test(text) && /looks at all your answers together/.test(text), text);
    text = await ask("What if I also lose 5 kg?"); check("weight: said to be no part of it, and the number stays", /Weight isn't part of this estimate|isn't part of the estimate/.test(text), text.slice(0, 700));
    text = await ask("What was my fasting blood glucose?"); check("the saved glucose is exact", /7\.2 mmol\/L/.test(text), text.slice(0, 400));
    text = await ask("What if my fasting glucose was 6.9 mmol/L?"); const glucose = await clinician({ glucose: 124.3 });
    check("an exact glucose is tried", (await cards.last().innerText()).includes(glucose) && /7\.2 → 6\.9 mmol\/L/.test(await cards.last().innerText()), [glucose, await cards.last().innerText()]);
    text = await ask("What was my actual saved glucose?"); check("the saved value is still the saved one", /7\.2 mmol\/L/.test(text), text.slice(0, 400));
    text = await ask("What is my LDL?"); check("no LDL is made up", /don't have that number/.test(text), text.slice(0, 400));
    text = await ask("What's the best I could reach?"); check("no best number is made up", /no agreed/.test(text) && !/\d+%/.test(text), text.slice(0, 500));

    // ---- the simulator
    await drawer.getByRole("button", { name: /what-if/i }).first().click().catch(() => {}); if (!(await sim.isVisible().catch(() => false))) await drawer.getByRole("button", { name: /Try a what-if/ }).click();
    await sim.getByText("Change something below").waitFor(); text = await sim.innerText();
    check("the simulator has the four factors, not weight, and says why", ["Smoking", "Blood pressure", "Cholesterol", "Blood sugar"].every((name) => text.includes(name)) && !/\nWeight\n/.test(text) && /Weight, activity, diet and alcohol are not part/.test(text), text);
    const row = (name) => sim.getByRole("listitem").filter({ hasText: new RegExp(`^${name}`) }).getByRole("button").first(), open = async (name) => { if ((await row(name).getAttribute("aria-expanded")) !== "true") await row(name).click(); };
    const press = async (name, times = 1) => { for (let i = 0; i < times; i += 1) await sim.getByRole("button", { name, exact: true }).click(); await p.waitForTimeout(400); await sim.locator('[aria-busy="true"]').waitFor({ state: "detached" }).catch(() => {}); await p.waitForTimeout(250); };
    const figure = () => sim.locator("[data-scenario-label]").innerText();
    await open("Blood sugar"); await press("Lower blood sugar by 0.2 mmol/L", 2); const g = await clinician({ glucose: 122.5 });
    check("two steps of glucose: 7.2 to 6.8, scored by the model", (await figure()) === g && /6\.8 mmol\/L/.test(await sim.innerText()), [g, await figure()]);
    await open("Blood pressure"); await press("Lower the top number by 5", 3); const both = await clinician({ glucose: 122.5, sys_bp: 133 });
    check("blood pressure as well", (await figure()) === both, [both, await figure()]); await fits("w2_simulator");
    await press("Lower the bottom number by 5"); check("the bottom number leaves the estimate where it was", (await figure()) === both, await figure());
    await sim.getByRole("button", { name: "Show in chat" }).click(); await sim.waitFor({ state: "detached" });
    check("the result goes to the chat with the same figure", (await cards.last().innerText()).includes(both), await cards.last().innerText());

    // ---- the action plan
    await drawer.getByLabel("Close chatbot").click(); await p.getByRole("button", { name: "Action Plan", exact: true }).locator("visible=true").first().click();
    await p.getByRole("button", { name: "Create plan" }).click(); const dialog = p.getByRole("dialog"), next = () => dialog.getByRole("button", { name: "Continue" }).click();
    const pick = async (t) => { const option = dialog.locator('[role="radio"], [role="checkbox"], button').filter({ hasText: t }).first(); if ((await option.getAttribute("aria-checked")) !== "true") await option.click(); };
    await pick("15–20 minutes"); await next(); await pick("Busy schedule"); await next(); await pick("Somewhat ready"); await next(); await pick("No preference"); await next();
    const groups = dialog.getByRole("radiogroup"); for (let i = 0; i < await groups.count(); i += 1) { const no = groups.nth(i).getByRole("radio", { name: "No" }); if ((await no.getAttribute("aria-checked")) !== "true") await no.click(); }
    await next(); await dialog.getByRole("button", { name: /Create (new )?plan/ }).click(); await p.locator("article").first().waitFor({ timeout: 40000 }); await p.waitForTimeout(600);
    check("a plan with at least three actions", (await p.locator("article").count()) >= 3 && !/None|null|NaN/.test(await main()), (await main()).slice(0, 700)); await fits("w3_plan");

    // ---- no percentage
    for (const [name, changes, words] of [["stroke", { earlier_stroke: "yes", diabetes_history: "yes" }, /previous heart condition or stroke/], ["under_30", { age: 25 }, /aged 30 and above/], ["under_30_diabetes", { age: 25, diabetes_history: "yes" }, /aged 30 and above/]]) {
      await save(changes); await p.reload(); await p.getByText("Last assessed").waitFor(); await p.waitForTimeout(500); text = (await main()).split("All check-ins")[0].split("Your estimate over time")[0];
      check(`${name}: the reason, once, and no number`, words.test(text) && !/\d%/.test(text) && (text.match(/High risk/g) || []).length <= 1, text); await p.screenshot({ path: path.join(SHOTS, `w4_${name}_${WIDTH}.png`), fullPage: true });
      await p.getByLabel("Open Virtual Care Navigator").click(); text = await ask("What if I quit smoking?"); check(`${name}: the chat has no number to try changes on`, /no percentage/.test(text) && !/\d+%/.test(text), text.slice(0, 600));
      text = await ask("What is my latest risk?"); check(`${name}: nor for the latest result`, words.test(text) && !/\d+%/.test(text), text.slice(0, 600));
      if (name !== "stroke") check(`${name}: no heart disease or stroke is claimed`, !/previous heart condition/.test(await drawer.innerText().then((t) => t.split("What if I quit smoking?").pop())));
      await drawer.getByRole("button", { name: /Try a what-if/ }).first().click(); await sim.getByText(/has no percentage/).waitFor(); check(`${name}: and the simulator says so`, true); await shot(`w5_${name}_simulator`);
      await sim.getByRole("button", { name: /^Back/ }).click(); await drawer.getByLabel("Close chatbot").click();
    }
    // ---- 9% and High, three times, for the trend
    for (let i = 0; i < 3; i += 1) await save({ sex: "female", age: 52, smoking_status: "no", diabetes_history: "yes", systolic_bp: 128, diastolic_bp: 80, total_cholesterol: 201.1, hdl_cholesterol: 46.4 });
    await p.reload(); await p.getByText("Your estimate over time").waitFor(); await p.waitForTimeout(700); text = await main();
    check("9% and High: explained, no bar, no coloured groups in the trend", /9%/.test(text) && /Why your risk category is High/.test(text) && /may therefore differ/.test(text) && !/Low: under 10%/.test(text) && (await p.getByRole("img", { name: /Your estimate sits/ }).count()) === 0, text.slice(0, 1200));
    await p.screenshot({ path: path.join(SHOTS, `w6_diabetes_9_high_${WIDTH}.png`), fullPage: true });
    check("no console errors or failed requests", log.length === 0, log);
  } catch (error) { check("script finished", false, error.message.slice(0, 800)); }
  await browser.close(); console.log(failed ? `${failed} FAILED` : "ALL PASSED"); process.exit(failed ? 1 : 0);
})();
