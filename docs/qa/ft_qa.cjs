// Adjusting a what-if on its card, and the comparison bars. In-memory server-api on 8010 (browser 8000 is routed there), real server-ml.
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

  const QUIT = { smoking_status: "no", cigarettes_per_day: undefined };
  const inline = (card) => card.getByRole("group", { name: "Adjust this what-if" });
  const press = async (card, name) => { await card.getByRole("button", { name, exact: true }).click(); await settle(card); };
  const how = (card) => card.getByRole("button", { name: "How do I get there?" });
  const matches = async (card, scenario, base = BASE) => { const e = await simulateDirect(base, { ...base, ...scenario }); return [(await hero(card)) === pct(e.scenario.risk_percentage) && drawn(await bars(card), Math.round(e.baseline.risk_percentage), Math.round(e.scenario.risk_percentage)), `${await hero(card)} vs ${e.scenario.risk_percentage}`]; };

  // ---------------- A: 1440 px, exact values ----------------
  {
    await save(BASE);
    const { context, page, log, net, drawer } = await session(browser, 1440);
    await ask(page, drawer, "What if I quit smoking and my cholesterol is 230?");
    let card = cards(drawer).last(); await inline(card).getByText("230 mg/dL").waitFor();
    const original = await hero(card), chatBefore = net.chat.length;
    let text = await inline(card).innerText();
    check("A", "only this result's two controls, without heading, goals or notes", /Smoking/.test(text) && /Cholesterol/.test(text) && !/Weight|Blood pressure|Blood sugar|Goal|milestone|check-in/.test(text) && !/Fine-tune/.test(await card.innerText()), text);
    const compare = card.getByRole("button", { name: "Compare", exact: true });

    const minus = card.getByRole("button", { name: "Lower cholesterol by 10 mg/dL" }), simBefore = net.simulate.length;
    for (let i = 0; i < 4; i += 1) await minus.click({ delay: 0 });
    await settle(card); text = await card.innerText();
    const [ok190, seen190] = await matches(card, { ...QUIT, total_cholesterol: 190 });
    check("A", "fast taps settle on 190 mg/dL: figures and bars are the server's", ok190 && /Quit smoking · Cholesterol 240 → 190 mg\/dL/.test(text), seen190 + text.slice(0, 200));
    check("A", "fast taps ask fewer times than tapped, and send no message", net.simulate.length - simBefore < 4 && net.chat.length === chatBefore, net.simulate.length - simBefore);
    check("A", "nothing of the Risk Explorer on the card", !/High risk|out of 100|100-people|Where to start/.test(text), text.slice(0, 300));
    await page.screenshot({ path: path.join(SHOTS, "ft_1440_live.png") });

    // Race: an earlier request answered late must not overwrite a newer tap.
    let delayed = false;
    await page.route("**/patient-assessments/simulate", async (route) => {
      const body = JSON.parse(route.request().postData());
      if (body.scenario.total_cholesterol === 180 && !delayed) { delayed = true; await new Promise((r) => setTimeout(r, 1500)); }
      await route.continue({ url: route.request().url() }).catch(() => {});
    });
    await minus.click(); await page.waitForTimeout(260); // 180 in flight (delayed)
    text = await card.innerText();
    check("A", "while calculating: no old figure, and comparing and the main question are off", /Calculating/.test(text) && (await card.locator("[data-scenario-label]").count()) === 0 && !/percentage points/.test(text) && (await compare.isDisabled()) && ((await how(card).count()) === 0 || (await how(card).isDisabled())), text);
    await minus.click(); await settle(card); await page.waitForTimeout(1600);
    const [ok170, seen170] = await matches(card, { ...QUIT, total_cholesterol: 170 });
    check("A", "a late answer for an older tap is ignored (170 mg/dL)", ok170 && /170 mg\/dL/.test(await card.innerText()), seen170);
    await page.unroute("**/patient-assessments/simulate");

    // Compare what is shown, with a new scenario
    const tunedLabel = await hero(card), sim = drawer.getByRole("region", { name: "Lifestyle Simulator" });
    await compare.click(); await sim.locator("[data-hero]").getByText(tunedLabel).first().waitFor(); await sim.getByRole("button", { name: /^See what changed/ }).click(); const cmp = (await sim.locator("[data-breakdown]").allInnerTexts()).map((line) => line.replace(/\s+/g, " "));
    check("A", "Compare: the adjusted result is Scenario A, and B is still to be made", /Quit smoking/.test(cmp[0]) && /Cholesterol 240 → 170 mg\/dL/.test(cmp[0]) && /Nothing changed yet/.test(cmp[1]) && (await sim.getByRole("tab", { name: "Scenario B", exact: true }).getAttribute("aria-selected")) === "true" && net.chat.length === chatBefore, JSON.stringify(cmp));
    await page.screenshot({ path: path.join(SHOTS, "ft_1440_compare.png") }); await sim.getByRole("button", { name: /^Back/ }).click();
    check("A", "back on the card, as it was", (await hero(card)) === tunedLabel && (await compare.evaluate((el) => el === document.activeElement)));

    // Taken back, tried again, everything back, Reset
    await press(card, "Keep"); const [okKeep, seenKeep] = await matches(card, { total_cholesterol: 170 });
    check("A", "taking smoking back keeps its control", okKeep && !/Quit smoking/.test(await card.innerText()) && (await card.getByRole("button", { name: "Quit", exact: true }).count()) === 1, seenKeep);
    await press(card, "Quit"); check("A", "and it can be tried again", (await matches(card, { ...QUIT, total_cholesterol: 170 }))[0]);
    await press(card, "Reset");
    check("A", "Reset restores this card's own result", (await hero(card)) === original && /240 → 230 mg\/dL/.test(await card.innerText()) && (await card.getByRole("button", { name: "Reset" }).count()) === 0, await card.innerText());
    await press(card, "Keep"); await press(card, "Raise cholesterol by 10 mg/dL"); text = await card.innerText();
    check("A", "everything taken back: says so, with nothing to reach", /Same values as your check-in/.test(text) && /No change on this score/.test(text) && (await how(card).count()) === 0, text);
    await press(card, "Reset");

    // Scoring down
    await page.route("**/patient-assessments/simulate", (route) => route.fulfill({ status: 503, contentType: "application/json", body: '{"detail":"down"}' }));
    await card.getByRole("button", { name: "Lower cholesterol by 10 mg/dL" }).click(); await settle(card); text = await card.innerText();
    check("A", "scoring down: says so with no figure for the change, and Try again and Reset", /Can't be worked out right now/.test(text) && (await card.locator('[data-bar="next"]').count()) === 0 && (await card.getByRole("button", { name: "Try again" }).count()) === 1 && (await card.getByRole("button", { name: "Reset" }).count()) === 1, text.slice(0, 300));
    await page.unroute("**/patient-assessments/simulate"); await press(card, "Try again");
    check("A", "Try again scores it", (await matches(card, { ...QUIT, total_cholesterol: 220 }))[0]);

    // Follow-ups are about what the card shows
    for (let i = 0; i < 3; i += 1) await press(card, "Lower cholesterol by 10 mg/dL");
    const shown = await hero(card);
    await drawer.getByLabel("Close chatbot").click(); await page.getByLabel("Open Virtual Care Navigator").click(); card = cards(drawer).last();
    await inline(card).getByText("190 mg/dL").waitFor(); await settle(card);
    check("A", "closing and opening the chat keeps the adjustment", (await hero(card)) === shown && /240 → 190 mg\/dL/.test(await card.innerText()), await hero(card));
    const before = await cards(drawer).count(); await how(card).click(); await idle(page);
    check("A", "'How do I get there?' is sent with exactly the adjusted changes, and the card stays", JSON.stringify(net.chat.at(-1).what_if_levers) === JSON.stringify({ smoking: { action: "quit" }, cholesterol: { mgdl: 190 } }) && (await cards(drawer).count()) === before && (await hero(card)) === shown, JSON.stringify(net.chat.at(-1).what_if_levers));
    await ask(page, drawer, "What if I also lose 2 kg?");
    const newest = cards(drawer).last(); await settle(newest);
    check("A", "'also' builds on the adjusted values", (await matches(newest, { ...QUIT, total_cholesterol: 190, weight: 80 }))[0] && /190 mg\/dL/.test(await newest.innerText()) && /82 → 80 kg/.test(await newest.innerText()), await newest.innerText());
    check("A", "the earlier card has no controls left", (await inline(cards(drawer).first()).count()) === 0 && (await cards(drawer).first().getByRole("button", { name: "Compare" }).count()) === 1);

    // Three changes: the full editor, with every change
    check("A", "three changes: no controls on the card, a way to the editor", (await inline(newest).count()) === 0 && (await newest.getByRole("button", { name: "Adjust these changes" }).count()) === 1);
    const sent = net.chat.length, combined = await hero(newest); await newest.getByRole("button", { name: "Adjust these changes" }).click();
    const editor = drawer.getByRole("region", { name: "Lifestyle Simulator" }); await editor.locator("[data-scenario-label]").waitFor(); text = await editor.innerText();
    check("A", "the simulator opens with all three, scored the same, without a message", (await editor.locator("[data-scenario-label]").innerText()) === combined && /80 kg/.test(text) && /190 mg\/dL/.test(text) && (await editor.getByRole("button", { name: /^Undo the/ }).count()) === 3 && net.chat.length === sent, text.slice(0, 400));
    await editor.getByRole("button", { name: /^Back/ }).click();

    // Unsafe
    await ask(page, drawer, "What if my blood pressure is 120/80?"); card = cards(drawer).last(); await inline(card).getByText("120", { exact: true }).waitFor();
    for (let i = 0; i < 6; i += 1) await card.getByRole("button", { name: "Lower the bottom number by 5" }).click();
    for (let i = 0; i < 7; i += 1) await card.getByRole("button", { name: "Lower the top number by 5" }).click();
    await settle(card); const first = card.locator(":scope > div").first();
    check("A", "unsafe 85/50: the warning is the card's first block", (await first.getAttribute("role")) === "alert" && /Below a safe blood pressure range/.test(await first.innerText()), await card.innerText());
    check("A", "unsafe: named next to the controls too", (await card.getByRole("button", { name: /^Warning: Below a safe blood pressure range/ }).count()) === 1);
    check("A", "unsafe: neutral difference, nothing to reach, nothing to stack", (await bars(card)).tone === "neutral" && !/How do I get there/.test(await drawer.innerText().then((t) => t.split("120/80?").pop())) && (await card.getByRole("button", { name: /^\+/ }).count()) === 0);
    await page.screenshot({ path: path.join(SHOTS, "ft_1440_unsafe.png") });
    check("A", "no console errors / unexpected 4xx-5xx", log.length === 0, log.join(" | "));
    await context.close();
  }

  // ---------------- B: 375 px, categories, missing height, diabetes, light smoker, stage 2 ----------------
  {
    const B = { ...BASE, height_cm: null, weight: null, weight_category: "overweight", diabetes_history: "yes", glucose_category: "well_above_normal",
      cigarettes_per_day: "under_10", systolic_bp: 150, diastolic_bp: 104, cholesterol_input_type: "category", total_cholesterol: null, cholesterol_category: "above_normal" };
    await save(B);
    const { context, page, log, net, drawer } = await session(browser, 375);
    await ask(page, drawer, "What if I get to a healthy weight and my cholesterol is normal?");
    let card = cards(drawer).last(); const weight = card.getByLabel("Weight group"), cholesterol = card.getByLabel("Cholesterol", { exact: true }); await weight.waitFor();
    check("B", "category answers: one list each with the tried value, no made-up number", (await weight.inputValue()) === "healthy" && (await cholesterol.inputValue()) === "normal" && !/ kg|mg\/dL/.test(await inline(card).innerText()), await inline(card).innerText());
    const chatBefore = net.chat.length; await weight.selectOption("obese"); await settle(card);
    const [okB, seenB] = await matches(card, { weight_category: "obese", cholesterol_input_type: "category", cholesterol_category: "normal" }, B);
    check("B", "another choice is scored at once, without a message", okB && net.chat.length === chatBefore, seenB);
    check("B", "a change for the worse in it: nothing to work towards", (await how(card).count()) === 0);
    check("B", "high-band caveat in view when either estimate is High", /less accurate at higher risk levels/.test(await card.innerText()));
    const inside = () => cards(drawer).last().evaluate((el) => el.scrollWidth <= el.clientWidth && [...el.querySelectorAll("button, li, select, [data-bar], [data-change-text]")].every((n) => n.getBoundingClientRect().right <= el.getBoundingClientRect().right + 0.5));
    check("B", "375 px: everything inside the card, no sideways scroll", (await inside()) && (await overflow(page)) <= 0);
    const small = await card.evaluate((el) => [...el.querySelectorAll("button, select")].map((b) => [b.innerText.slice(0, 20), b.getBoundingClientRect().height]).filter(([, height]) => height < 43.5));
    check("B", "375 px: every control is at least 44 px high", small.length === 0, JSON.stringify(small));
    await page.screenshot({ path: path.join(SHOTS, "ft_375_panel.png") });
    await press(card, "More"); await press(card, "Change other factors");
    const editor = drawer.getByRole("region", { name: "Lifestyle Simulator" }); await editor.getByText("Blood sugar").first().waitFor(); let panel = ""; for (const name of ["Smoking", "Blood pressure"]) { const row = editor.getByRole("listitem").filter({ hasText: new RegExp(`^${name}`) }).getByRole("button").first(); if ((await row.getAttribute("aria-expanded")) !== "true") await row.click(); panel += await editor.innerText(); }
    check("B", "the simulator keeps the notes: light smoker, blood sugar and stage 2 with the doctor", /only counts 10 or more a day/.test(panel) && /Managed with your doctor/.test(panel) && /Target below 140\/80 \(with your doctor\)/.test(panel) && /Bottom below 100 \(with your doctor\)/.test(panel), panel);
    check("B", "and the changes made on the card", (await editor.getByRole("button", { name: /^Undo the/ }).count()) === 2);
    await editor.getByRole("button", { name: /^Back/ }).click();
    await ask(page, drawer, "What if my blood pressure is 139/79 and I quit smoking?"); card = cards(drawer).last(); await inline(card).getByText("139", { exact: true }).waitFor();
    check("B", "375 px: blood pressure and smoking fit", (await inside()) && (await overflow(page)) <= 0, await card.innerText());
    await page.screenshot({ path: path.join(SHOTS, "ft_375_bars.png") });
    check("B", "no console errors / unexpected 4xx-5xx", log.length === 0, log.join(" | "));
    await context.close();
  }

  await browser.close();
  console.log(results.join("\n"));
  console.log(`\n${results.filter((r) => r.startsWith("PASS")).length}/${results.length} passed`);
  process.exit(results.every((r) => r.startsWith("PASS")) ? 0 : 1);
})().catch((e) => { console.log(results.join("\n")); console.error("FAILED", e.message.slice(0, 700)); process.exit(1); });
