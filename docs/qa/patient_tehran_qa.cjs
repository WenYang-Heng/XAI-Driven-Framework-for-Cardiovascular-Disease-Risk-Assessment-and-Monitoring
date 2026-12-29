// The patient assessment on the Tehran model: exact readings, result, reasons, no percentage, history, reload. Compares each percentage with the clinician's endpoint.
// Needs: a FRESH docs/qa/qa_server.py on QA_PORT, server-ml on 8001, vite on 5173. Optional: WIDTH=1440 or 375.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const SHOTS = path.join(__dirname, "shots", "tehran"); fs.mkdirSync(SHOTS, { recursive: true });
const HOST = `localhost:${process.env.QA_PORT || 8010}`, WIDTH = Number(process.env.WIDTH || 1440), EMAIL = "test.patient@cardioxai.test";
const password = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((l) => l.includes("test.patient@")).trim().split(/\s+/)[2];
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${WIDTH}: ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 900)}`); };
const clinician = async (changes = {}) => {
  const body = { model_name: "tehran_network", sex: 1, age: 58, current_smoker: 1, bp_meds: 0, prevalent_stroke: 0, prevalent_chd: 0, diabetes: 0, tot_chol: 232, hdl: 42.5, sys_bp: 148, dia_bp: 92, glucose: 104.5, ...changes };
  return `${Math.round((await (await fetch("http://localhost:8001/predict", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })).json()).risk_score * 100)}%`;
};

(async () => {
  const browser = await chromium.launch(); const log = [];
  try {
    const context = await browser.newContext({ viewport: { width: WIDTH, height: 900 } });
    await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
    const p = await context.newPage(); p.setDefaultTimeout(9000);
    p.on("pageerror", (e) => log.push("pageerror " + e.message));
    p.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) log.push(m.text().slice(0, 250)); });
    p.on("response", (r) => { if (r.status() >= 400 && !/api\/profile|appointments\/me\/doctor/.test(r.url())) log.push(`HTTP ${r.status()} ${r.url()}`); });
    await p.goto("http://localhost:5173/"); await p.fill('input[type="email"]', EMAIL); await p.locator('input[type="password"]').first().fill(password); await p.locator('button[type="submit"]').click();
    const button = (name) => p.getByRole("button", { name }).locator("visible=true").first(), body = () => p.locator("main").innerText();
    const fits = async (name) => { await p.waitForTimeout(400); const wide = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth); check(`${name}: no sideways scroll`, wide <= 0, wide); await p.screenshot({ path: path.join(SHOTS, `${name}_${WIDTH}.png`), fullPage: true }); };
    const choose = (group, answer) => p.getByRole("group", { name: group }).getByRole("button", { name: answer, exact: true }).click();
    const next = () => button("Continue").click(), assess = async () => { await button("Assess").click(); await p.getByText("Last assessed").waitFor(); await p.waitForTimeout(500); };

    await button("Start assessment").click(); await p.getByLabel(/^Age/).waitFor();
    await next(); check("nothing is chosen for the patient, not even sex", (await p.getByText("Choose an answer.").count()) === 1 && (await p.getByText("Enter your age.").count()) === 1);
    await choose("Sex", "Male"); await p.getByLabel(/^Age/).fill("58"); await p.getByLabel(/^Height/).fill("170"); await p.getByLabel(/^Weight/).fill("82"); await fits("1_about"); await next();
    await p.getByLabel(/^Systolic/).fill("148"); await p.getByLabel(/^Diastolic/).fill("92");
    const total = p.getByLabel(/^Total cholesterol/), hdl = p.getByLabel(/^HDL/), glucose = p.getByLabel(/^Fasting blood glucose/);
    await total.pressSequentially("232"); await hdl.fill("1.15"); await next();
    check("a wrong unit, too many decimals and an empty reading are each explained", (await p.getByText(/2\.1 to 18\.1 mmol\/L/).count()) === 1 && (await p.getByText(/one decimal place/).count()) === 1 && (await p.getByText("Enter your fasting blood glucose.").count()) === 1, await body()); await fits("2_numbers_problems");
    await total.fill(""); await total.pressSequentially("6.0"); await hdl.fill(""); await hdl.pressSequentially("1.1"); await glucose.pressSequentially("5.8");
    check("decimals can be typed key by key", (await total.inputValue()) === "6.0" && (await hdl.inputValue()) === "1.1" && (await glucose.inputValue()) === "5.8"); await fits("2_numbers"); await next();
    await next(); check("each unanswered question asks for an answer", (await p.getByText("Choose an answer.").count()) === 7, await p.getByText("Choose an answer.").count());
    for (const [group, answer] of [[/blood pressure medicine/, "No"], [/have diabetes/, "No"], [/had heart disease/, "No"], [/had a stroke/, "No"], [/currently smoke/, "Yes"], [/physical activity/, "No"], [/alcohol/, "No"]]) await choose(group, answer);
    await fits("3_history"); await next(); const review = await body();
    check("the review shows the exact readings", ["6.0 mmol/L", "1.1 mmol/L", "5.8 mmol/L", "148/92 mmHg"].every((t) => review.includes(t)), review); await fits("4_review"); await assess();
    let text = await body(); const first = await clinician();
    check("the percentage is the clinician's", text.includes(first) && /High risk/.test(text), [first, text.slice(0, 900)]);
    check("reasons: smoking first, compared with a typical man of 58", /typical man of 58/.test(text) && text.indexOf("You smoke") > 0 && text.indexOf("You smoke") < text.indexOf("148/92"), text.slice(0, 1500));
    check("a raised glucose is not called good news", !/5\.8 mmol\/L/.test(text) || /still at or above 5\.6|Blood sugar\s+5\.8/.test(text), text); await fits("5_result");
    await p.reload(); await p.getByText("Last assessed").waitFor(); check("the same result after a reload", (await body()).includes(first));
    await button(/^View check-in/).click(); await button("Continue").click(); await p.waitForTimeout(300); check("the saved answers open with the exact readings", (await total.inputValue()) === "6" && (await glucose.inputValue()) === "5.8" && (await total.isDisabled()), [await total.inputValue(), await glucose.inputValue()]);
    await button(/^Risk Explorer$/).click();

    const retake = async (step, change) => { await button("Retake assessment").click(); await p.getByLabel(/^Age/).waitFor(); for (let i = 0; i < 3; i += 1) { if (i === step) await change(); await next(); } await assess(); return body(); };
    const noticed = async () => { await button("Retake assessment").click(); await p.getByLabel(/^Age/).waitFor(); const shown = await p.getByText(/filled in your previous answers/).count(); await button(/^Risk Explorer$/).click(); return shown === 1; };
    check("a retake says the answers are from last time", await noticed());
    text = await retake(2, () => choose(/currently smoke/, "No")); const quit = await clinician({ current_smoker: 0 });
    check("a retake keeps the other answers, and is compared with the first", text.includes(quit) && text.includes(`Down from ${first}`), [quit, text.slice(-700)]);
    text = await retake(2, () => choose(/have diabetes/, "Yes")); const diabetes = await clinician({ current_smoker: 0, diabetes: 1 });
    check("diabetes: high risk by guidance, with the estimate", text.includes(diabetes) && /Why your risk category is High/.test(text), text.slice(0, 900)); await fits("6_diabetes");
    text = await retake(2, () => choose(/had a stroke/, "Yes")); const latest = text.slice(0, text.indexOf("Your estimate over time"));
    check("an earlier stroke: high risk, the reason, and no percentage", /High risk/.test(latest) && /previous heart condition or stroke/.test(latest) && !/\d%/.test(latest), latest); await fits("7_no_percentage");
    check("the list has no made-up 0%", !/\b0%/.test(text.slice(text.indexOf("All check-ins"))), text.slice(-700));
    check("no console errors or failed requests", log.length === 0, log);
  } catch (error) { check("script finished", false, error.message.slice(0, 700)); }
  await browser.close(); console.log(failed ? `${failed} FAILED` : "ALL PASSED"); process.exit(failed ? 1 : 0);
})();
