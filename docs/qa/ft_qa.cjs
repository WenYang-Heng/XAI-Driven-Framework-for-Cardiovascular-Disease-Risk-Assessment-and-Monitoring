// Fine-tune and the comparison bars. In-memory server-api on 8010 (browser 8000 is routed there), real server-ml.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const SHOTS = path.join(__dirname, "shots"); fs.mkdirSync(SHOTS, { recursive: true });
const API = `http://localhost:${process.env.QA_PORT || 8010}`;
const USER_ID = "795826f1-d45f-4459-bc04-367b176fbd01";
const pw = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((l) => l.includes("test.patient@")).trim().split(/\s+/)[2];
const BASE = { user_id: USER_ID, age: 62, sex: "male", height_cm: 170, weight: 82, bp_input_type: "exact", systolic_bp: 130, diastolic_bp: 85,
  cholesterol_input_type: "exact", total_cholesterol: 240, glucose_category: "normal", diabetes_history: "no", smoking_status: "yes",
  cigarettes_per_day: "10_or_more", diagnosed_hypertension: "yes", activity_level: "low", alcohol_intake: "no" };
const results = [];
const check = (group, name, ok, detail = "") => results.push(`${ok ? "PASS" : "FAIL"} [${group}] ${name}${ok ? "" : "  -> " + String(detail).replace(/\n/g, " | ").slice(0, 300)}`);

async function save(intake) {
  const r = await fetch(`${API}/api/patient-assessments`, { method: "POST", headers: await jsonHeaders("test.patient@cardioxai.test", pw), body: JSON.stringify(intake) });
  if (!r.ok) throw new Error(`assessment ${r.status} ${await r.text()}`);
}
async function simulateDirect(baseline, scenario) {
  const r = await fetch(`${API}/api/patient-assessments/simulate`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ baseline, scenario }) });
  return r.json();
}
const pct = (v) => (v < 0.5 ? "<1%" : `${Math.round(v)}%`);

async function session(browser, width) {
  const context = await browser.newContext({ viewport: { width, height: 900 } });
  await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", `localhost:${process.env.QA_PORT || 8010}`) }));
  const page = await context.newPage();
  const log = []; const net = { chat: [], simulate: [] };
  // A failed request is reported with its address by the response listener below, so the generic console line is skipped.
  page.on("console", (m) => { if (m.type() === "error" && !/status of (503|404)/.test(m.text())) log.push(m.text().slice(0, 200)); });
  page.on("pageerror", (e) => log.push("pageerror " + e.message));
  page.on("request", (req) => {
    if (/api\/chatbot\//.test(req.url())) net.chat.push(JSON.parse(req.postData() || "{}"));
    if (/patient-assessments\/simulate/.test(req.url())) net.simulate.push(JSON.parse(req.postData() || "{}"));
  });
  page.on("response", (res) => { if (res.status() >= 400 && !/appointments\/me\/doctor|api\/profile|simulate/.test(res.url())) log.push(`HTTP ${res.status()} ${res.url()}`); });
  await page.goto("http://localhost:5173/");
  await page.fill('input[type="email"]', "test.patient@cardioxai.test");
  await page.locator('input[type="password"]').first().fill(pw);
  await page.locator('button[type="submit"]').click();
  await page.getByLabel("Open Virtual Care Navigator").waitFor({ timeout: 30000 });
  await page.waitForTimeout(1000);
  await page.getByLabel("Open Virtual Care Navigator").click();
  const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" });
  const newChat = drawer.getByLabel("New chat");
  if (await newChat.isEnabled()) { await newChat.click(); await drawer.getByRole("button", { name: "Start new chat" }).click(); }
  return { context, page, log, net, drawer };
}
const idle = async (page) => { await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]'), null, { timeout: 60000 }); await page.waitForTimeout(400); };
async function ask(page, drawer, text) {
  await drawer.getByLabel("Message the Virtual Care Navigator").fill(text);
  await drawer.getByLabel("Send message").click();
  await idle(page);
}
const cards = (drawer) => drawer.getByRole("article", { name: "What-if result" });
// Settled: spinner hidden and no debounce pending (aria-busy false on the hero).
const settle = async (card) => { await card.page().waitForTimeout(260); await card.locator('[aria-busy="true"]').waitFor({ state: "detached", timeout: 15000 }).catch(() => {}); await card.page().waitForTimeout(150); };
const hero = (card) => card.locator("[data-scenario-label]").innerText();
/** The bars as drawn, as a percentage of their track, and the tone. */
const bars = (card) => card.locator("[data-tone]").evaluate((el) => {
  const share = (name) => { const bar = el.querySelector(`[data-bar="${name}"]`); return bar ? (bar.getBoundingClientRect().width / bar.parentElement.getBoundingClientRect().width) * 100 : null; };
  return { now: share("now"), next: share("next"), tone: el.dataset.tone };
});
const drawn = (b, now, next) => Math.abs(b.now - now) < 0.6 && Math.abs(b.next - next) < 0.6;
const overflow = (page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

(async () => {
  const browser = await chromium.launch();

  // ---------------- A: 1440 px, exact values ----------------
  {
    await save(BASE);
    const { context, page, log, net, drawer } = await session(browser, 1440);
    await ask(page, drawer, "What if I quit smoking?");
    let card = cards(drawer).last();
    const original = await hero(card);
    check("A", "latest card shows Fine-tune", (await card.getByRole("button", { name: /Fine-tune/ }).count()) === 1);
    await card.getByRole("button", { name: /Fine-tune/ }).click();
    await card.getByRole("button", { name: "Pin scenario" }).waitFor({ timeout: 15000 });
    const panel = await card.getByRole("group", { name: "Fine-tune this scenario" }).innerText();
    check("A", "controls: smoking Quit/Keep, weight kg + BMI, BP steppers + target, cholesterol mg/dL, blood sugar pills",
      /Quit/.test(panel) && /Keep/.test(panel) && /82 kg · BMI 28\.4/.test(panel) && /Top 130/.test(panel) && /Bottom 85 mmHg/.test(panel) && /Target below 140\/90/.test(panel) && !/with your doctor/.test(panel) && /240 mg\/dL/.test(panel) && /Above normal/.test(panel), panel);
    check("A", "BMI goal 23 and score milestone 25 shown", /Goal: BMI below 23/.test(panel) && /milestone: below 25/.test(panel), panel);

    const headerPin = card.getByRole("button", { name: /^Pin(ned)?$/ });
    await headerPin.click(); // the card's own result, before anything is adjusted
    const chatBefore = net.chat.length;
    // Rapid taps: 5 x cholesterol -10 -> 190 (crosses 200).
    const minus = card.getByRole("button", { name: "Lower cholesterol by 10 mg/dL" });
    const simBefore = net.simulate.length;
    for (let i = 0; i < 5; i += 1) await minus.click({ delay: 0 });
    await settle(card);
    const expected1 = await simulateDirect(BASE, { ...BASE, smoking_status: "no", cigarettes_per_day: undefined, total_cholesterol: 190 });
    const shown1 = await hero(card);
    check("A", "rapid taps settle on the final value (190 mg/dL) and its server estimate", /190 mg\/dL/.test(await card.innerText()) && shown1 === pct(expected1.scenario.risk_percentage), `${shown1} vs ${expected1.scenario.risk_percentage}`);
    check("A", "rapid taps debounced (fewer /simulate calls than taps)", net.simulate.length - simBefore < 5, net.simulate.length - simBefore);
    check("A", "live update sent no chat message", net.chat.length === chatBefore);
    const text1 = await card.innerText();
    const expectedChange = (() => { const w = Math.round(expected1.scenario.risk_percentage) - Math.round(expected1.baseline.risk_percentage); return Math.abs(w); })();
    check("A", "delta in percentage points matches server figures", new RegExp(`${expectedChange} percentage points? lower`).test(text1), text1.slice(0, 200));
    check("A", "the title follows the change: cholesterol 240 → 190 mg/dL", /Quit smoking · Cholesterol 240 → 190 mg\/dL/.test(text1), text1.slice(0, 200));
    const g1 = await bars(card);
    const nowP = Math.round(expected1.baseline.risk_percentage), newP = Math.round(expected1.scenario.risk_percentage);
    check("A", "both bars are the server's figures out of 100", drawn(g1, nowP, newP) && g1.tone === "lower", JSON.stringify(g1));
    check("A", "nothing of the Risk Explorer on the card", !/High risk|out of 100|100-people|Where to start/.test(text1), text1.slice(0, 300));

    // Race: an earlier request answered late must not overwrite a newer tap.
    let delayed = false;
    await page.route("**/patient-assessments/simulate", async (route) => {
      const body = JSON.parse(route.request().postData());
      if (body.scenario.total_cholesterol === 180 && !delayed) { delayed = true; await new Promise((r) => setTimeout(r, 1500)); }
      await route.continue({ url: route.request().url() }).catch(() => {});
    });
    await minus.click(); await page.waitForTimeout(260); // 180 in flight (delayed)
    check("A", "adjusted and calculating: the header's pin is gone, Pin scenario is off", (await headerPin.count()) === 0 && (await card.getByRole("button", { name: "Pin scenario" }).isDisabled()));
    await minus.click(); // 170
    await settle(card); await page.waitForTimeout(1600);
    const expected2 = await simulateDirect(BASE, { ...BASE, smoking_status: "no", cigarettes_per_day: undefined, total_cholesterol: 170 });
    check("A", "late answer for an older tap is ignored (shows 170 mg/dL estimate)", (await hero(card)) === pct(expected2.scenario.risk_percentage) && /170 mg\/dL/.test(await card.innerText()), await hero(card));
    await page.unroute("**/patient-assessments/simulate");
    await page.screenshot({ path: path.join(SHOTS, "ft_1440_live.png") });

    // Pin the tuned scenario + the original card -> Compare (2).
    const tunedLabel = await hero(card);
    await card.getByRole("button", { name: "Pin scenario" }).click();
    check("A", "adjusted: Pin scenario is the only pin", (await headerPin.count()) === 0);
    await drawer.getByRole("button", { name: /Compare \(2\)/ }).click();
    const cmp = await page.locator('section[aria-label="Compare pinned results"]').innerText();
    check("A", "fine-tuned scenario pinned into Compare (2), no chat call", /Scenario A/i.test(cmp) && /Scenario B/i.test(cmp) && cmp.includes(tunedLabel) && /Cholesterol level: 170 mg\/dL/.test(cmp) && net.chat.length === chatBefore, cmp.slice(0, 300));
    await page.screenshot({ path: path.join(SHOTS, "ft_1440_compare.png") });
    await page.getByRole("button", { name: "Close compare" }).click();

    // Unsafe BP: 130/85 -> 85/50.
    const bottomDown = card.getByRole("button", { name: "Lower the bottom number by 5" });
    const topDown = card.getByRole("button", { name: "Lower the top number by 5" });
    for (let i = 0; i < 7; i += 1) await bottomDown.click();
    for (let i = 0; i < 9; i += 1) await topDown.click();
    await settle(card);
    const unsafeText = await card.innerText();
    const first = card.locator(":scope > div").first();
    check("A", "BP stepped to 85/50", /Top 85/.test(unsafeText) && /Bottom 50 mmHg/.test(unsafeText), unsafeText.slice(0, 400));
    check("A", "unsafe: danger banner is the card's first block (role=alert)", (await first.getAttribute("role")) === "alert" && /Below a safe blood pressure range/.test(await first.innerText()));
    check("A", "unsafe: the difference is neutral (never green)", (await bars(card)).tone === "neutral" && !(await card.locator("[data-change-text]").getAttribute("class")).includes("emerald"));
    check("A", "unsafe: 'Ask AI how to reach this' disabled", await card.getByRole("button", { name: "Ask AI how to reach this" }).isDisabled());
    check("A", "unsafe: no '+' stacking chips", (await card.getByRole("button", { name: /^\+/ }).count()) === 0);
    check("A", "unsafe: no 'How do I get there?'", (await card.getByRole("button", { name: "How do I get there?" }).count()) === 0);
    await page.screenshot({ path: path.join(SHOTS, "ft_1440_unsafe.png") });

    // Reset restores the original levers and numbers.
    await card.getByRole("button", { name: "Reset" }).last().click();
    await settle(card);
    check("A", "Reset brings the header's pin back", (await headerPin.count()) === 1);
    check("A", "Reset restores the card's own estimate", (await hero(card)) === original && /240 mg\/dL/.test(await card.innerText()), await hero(card));

    // 503 on /simulate: calm inline retry, no numbers.
    await page.route("**/patient-assessments/simulate", (route) => route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"down"}' }));
    await card.getByRole("button", { name: "Lower weight by 2 kg" }).click();
    await settle(card);
    const down = await card.innerText();
    check("A", "server-ml down: inline 'Can't be worked out right now' + Try again, no scenario %", /Can't be worked out right now/.test(down) && (await card.locator("[data-scenario-label]").count()) === 0 && (await card.locator('[data-bar="next"]').count()) === 0, down.slice(0, 300));
    await page.unroute("**/patient-assessments/simulate");
    await card.getByRole("button", { name: "Try again" }).click();
    await settle(card);
    const expected3 = await simulateDirect(BASE, { ...BASE, smoking_status: "no", cigarettes_per_day: undefined, weight: 80, weight_category: "unsure" });
    check("A", "Try again re-scores the tuned scenario", (await hero(card)) === pct(expected3.scenario.risk_percentage), `${await hero(card)} vs ${expected3.scenario.risk_percentage}`);

    // Ask AI with the exact levers: one chat message, new card has the same estimate.
    const chatCount = net.chat.length;
    await card.getByRole("button", { name: "Ask AI how to reach this" }).click();
    await idle(page);
    const sent = net.chat.slice(chatCount);
    check("A", "Ask AI sends one message with the exact fine-tuned levers", sent.length === 1 && sent[0].from_chip === true &&
      JSON.stringify(sent[0].what_if_levers) === JSON.stringify({ smoking: { action: "quit" }, weight: { kg: 80 } }), JSON.stringify(sent.map((s) => s.what_if_levers)));
    const newest = cards(drawer).last();
    check("A", "reply card scores the same scenario", (await hero(newest)) === pct(expected3.scenario.risk_percentage), await hero(newest));
    const total = await cards(drawer).count();
    let olderWithTune = 0; for (let i = 0; i < total - 1; i += 1) olderWithTune += await cards(drawer).nth(i).getByRole("button", { name: /Fine-tune/ }).count();
    check("A", "older cards have no Fine-tune; newest has it; Pin kept on all", olderWithTune === 0 && (await newest.getByRole("button", { name: /Fine-tune/ }).count()) === 1 && (await cards(drawer).first().getByRole("button", { name: /^Pin|Pinned/ }).count()) === 1);
    check("A", "no console errors / unexpected 4xx-5xx", log.length === 0, log.join(" | "));
    await context.close();
  }

  // ---------------- B: 375 px, categorical / missing / diabetes / light smoker / stage 2 ----------------
  {
    const B = { ...BASE, height_cm: null, weight: null, weight_category: "overweight", diabetes_history: "yes", glucose_category: "well_above_normal",
      cigarettes_per_day: "under_10", systolic_bp: 150, diastolic_bp: 104, cholesterol_input_type: "category", total_cholesterol: null, cholesterol_category: "above_normal" };
    await save(B);
    const { context, page, log, net, drawer } = await session(browser, 375);
    await ask(page, drawer, "What if I quit smoking?");
    const card = cards(drawer).last();
    await card.getByRole("button", { name: /Fine-tune/ }).click();
    await card.getByRole("button", { name: "Pin scenario" }).waitFor({ timeout: 15000 });
    const panel = await card.getByRole("group", { name: "Fine-tune this scenario" }).innerText();
    check("B", "light smoker note", /only counts 10 or more a day/.test(panel), panel);
    check("B", "no height: weight-group pills, no kg stepper, no invented weight", /Weight group/.test(panel) && /Overweight/.test(panel) && !/ kg/.test(panel), panel);
    check("B", "cholesterol entered as a category: category pills", (await card.getByRole("group", { name: "Cholesterol" }).count()) === 1 && !/mg\/dL ·|Lower cholesterol/.test(panel));
    check("B", "diabetes: blood sugar locked 'Managed with your doctor'", /Managed with your doctor/.test(panel) && (await card.getByRole("group", { name: "Blood sugar" }).count()) === 0);
    check("B", "diabetes + stage 2 BP: target below 140/80 '(with your doctor)'", /Target below 140\/80 \(with your doctor\)/.test(panel) && /Bottom below 100 \(with your doctor\)/.test(panel), panel);
    const chatBefore = net.chat.length;
    await card.getByRole("button", { name: "Healthy", exact: true }).click();
    await settle(card);
    const expected = await simulateDirect(B, { ...B, smoking_status: "no", cigarettes_per_day: undefined, weight_category: "healthy" });
    check("B", "weight group pill updates the estimate via /simulate", (await hero(card)) === pct(expected.scenario.risk_percentage) && net.chat.length === chatBefore, `${await hero(card)} vs ${expected.scenario.risk_percentage}`);
    check("B", "bars match the server's figures", drawn(await bars(card), Math.round(expected.baseline.risk_percentage), Math.round(expected.scenario.risk_percentage)), JSON.stringify(await bars(card)));
    check("B", "high-band caveat in view, and only when either estimate is High", /less accurate at higher risk levels/.test(await card.innerText()) === [expected.baseline, expected.scenario].some((point) => point.risk_category === "high"));
    const cardOverflow = await card.evaluate((el) => el.scrollWidth - el.clientWidth);
    const inside = await card.evaluate((el) => [...el.querySelectorAll("button, li, [data-bar], [data-change-text]")].every((n) => n.getBoundingClientRect().right <= el.getBoundingClientRect().right + 0.5));
    check("B", "375 px: no sideways scroll, everything inside the card", cardOverflow <= 0 && (await overflow(page)) <= 0 && inside, `${cardOverflow} / ${await overflow(page)} / ${inside}`);
    const small = await card.evaluate((el) => [...el.querySelectorAll('[role="group"] button, [data-stepper] button')].filter((b) => b.getBoundingClientRect().height < 44).length);
    check("B", "375 px: control touch targets >= 44 px", small === 0, small);
    await card.locator("[data-tone]").scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(SHOTS, "ft_375_bars.png") });
    await card.getByRole("group", { name: "Fine-tune this scenario" }).scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(SHOTS, "ft_375_panel.png") });
    check("B", "no console errors / unexpected 4xx-5xx", log.length === 0, log.join(" | "));
    await context.close();
  }

  await browser.close();
  console.log(results.join("\n"));
  console.log(`\n${results.filter((r) => r.startsWith("PASS")).length}/${results.length} passed`);
})().catch((e) => { console.error("FAILED", e.stack); process.exit(1); });
