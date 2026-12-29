// What-if meaning in the chat: denied, someone else's, unsupported, relative and unclear changes, at 1440 and 375 px.
// Needs: docs/qa/qa_server.py on 8010 or QA_PORT (in memory, fake AI), server-ml on 8001, vite on 5173.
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
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 400)}`); };

async function run(browser, width) {
  const context = await browser.newContext({ viewport: { width, height: 900 } });
  await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
  const page = await context.newPage(); page.setDefaultTimeout(15000);
  const errors = []; page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("http://localhost:5173/");
  await page.fill('input[type="email"]', PATIENT); await page.locator('input[type="password"]').first().fill(password);
  await page.locator('button[type="submit"]').click();
  await page.getByLabel("Open Virtual Care Navigator").waitFor(); await page.waitForTimeout(1200);
  await page.getByLabel("Open Virtual Care Navigator").click();
  const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" });
  const settled = async () => { await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]')); };
  const ask = async (text) => { await drawer.getByLabel("Message the Virtual Care Navigator").fill(text); await drawer.getByLabel("Send message").click(); await settled(); };
  const cards = drawer.getByRole("article", { name: "What-if result" });
  const last = () => drawer.getByRole("article").last();

  for (const [text, reason] of [["What if I don't quit smoking?", /Without stopping smoking/], ["What if my dad quit smoking?", /your own saved results/],
    ["What if my LDL cholesterol is 130?", /total cholesterol, not LDL/], ["What if I stop my medication and quit smoking?", /doctor or pharmacist/]]) {
    await ask(text);
    const thread = (await drawer.innerText()).split(text).pop();
    check(`${width}: no card, reason shown once: ${text}`, (await cards.count()) === 0 && thread.split(reason).length === 2, thread);
  }
  await page.screenshot({ path: path.join(SHOTS, `meaning_reason_${width}.png`) });
  await ask("What if my cholesterol is reduced by 10%?");
  check(`${width}: 10% lower becomes 5.6 mmol/L`, /5\.6 mmol\/L/.test(await cards.last().innerText()), await cards.last().innerText());
  await ask("What if I quit smoking and my HDL goes up to 60?");
  check(`${width}: says once that HDL was left out`, (await drawer.innerText()).split("my HDL goes up to 60?").pop().split(/not HDL/).length === 2 && /Quit smoking/.test(await cards.last().innerText()));
  await page.screenshot({ path: path.join(SHOTS, `meaning_card_${width}.png`) });
  await ask("What if I lose 5 kg?"); await ask("also lose 3 kg");
  const before = await cards.count();
  await last().getByRole("button", { name: /Lose 8 kg in total/ }).click(); await settled();
  check(`${width}: "also lose 3 kg" asks, and the answer gives 74 kg`, (await cards.count()) === before + 1 && /74 kg/.test(await cards.last().innerText()), await cards.last().innerText());
  await ask("What if I also quit smoking?");
  await cards.last().getByRole("button", { name: "More" }).click(); await cards.last().getByRole("button", { name: /Remove the smoking change/ }).click(); await settled();
  const text = await cards.last().innerText();
  check(`${width}: removing a change from the card still works`, /74 kg/.test(text) && !/Quit smoking/.test(text), text);
  check(`${width}: no sideways scroll or page errors`, errors.length === 0 && (await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)), errors);
  await context.close();
}
(async () => {
  const saved = await fetch(`http://${HOST}/api/patient-assessments`, { method: "POST", headers: await jsonHeaders(PATIENT, password), body: JSON.stringify(BASE) });
  if (!saved.ok) throw new Error(`assessment ${saved.status}`);
  const browser = await chromium.launch();
  try { await Promise.all([1440, 375].map((width) => run(browser, width))); } finally { await browser.close(); }
  console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})().catch((error) => { console.error("ABORTED", error.message.slice(0, 600)); process.exit(1); });
