// The what-if result in the conversation: one, two, unchanged, higher, unsafe and several in a row, with screenshots of the whole page.
// Needs: a FRESH docs/qa/qa_server.py on 8010 or QA_PORT (in memory, fake AI), server-ml on 8001, vite on 5173. WIDTH=375 for a phone.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const SHOTS = path.join(__dirname, "shots", "result-card"); fs.mkdirSync(SHOTS, { recursive: true });
const HOST = `localhost:${process.env.QA_PORT || 8010}`, PATIENT = "test.patient@cardioxai.test", WIDTH = Number(process.env.WIDTH || 1280);
const password = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((line) => line.includes(PATIENT)).trim().split(/\s+/)[2];
const BASE = { user_id: "795826f1-d45f-4459-bc04-367b176fbd01", age: 62, sex: "male", height_cm: 170, weight: 82, bp_input_type: "exact", systolic_bp: 150, diastolic_bp: 92,
  cholesterol_input_type: "exact", total_cholesterol: 240, glucose_category: "normal", diabetes_history: "no", smoking_status: "yes",
  cigarettes_per_day: "10_or_more", diagnosed_hypertension: "yes", activity_level: "low", alcohol_intake: "no" };
const QUIT = { smoking_status: "no", cigarettes_per_day: undefined };
const CASES = [
  { name: "one-change", ask: "What if I quit smoking?", scenario: QUIT, tone: "lower", title: /^Quit smoking$/m },
  { name: "two-changes", ask: "What if I quit smoking and lose 2 kg?", scenario: { ...QUIT, weight: 80 }, tone: "lower", title: /^Quit smoking · Weight 82 → 80 kg$/m },
  { name: "unchanged", ask: "What if I lose 2 kg?", scenario: { weight: 80 }, tone: "neutral", title: /^Weight 82 → 80 kg$/m },
  { name: "higher", ask: "What if my bottom blood pressure number is 105?", scenario: { diastolic_bp: 105 }, tone: "higher", title: /^Blood pressure 150\/92 → 150\/105 mmHg$/m },
  { name: "unsafe", ask: "What if my blood pressure is 85/50?", scenario: { systolic_bp: 85, diastolic_bp: 50 }, tone: "neutral", title: /^Blood pressure 150\/92 → 85\/50 mmHg$/m },
];
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${WIDTH}: ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 700)}`); };
const pct = (value) => (value < 0.5 ? "<1%" : `${Math.round(value)}%`);

(async () => {
  const headers = await jsonHeaders(PATIENT, password);
  const post = async (route, body) => { const r = await fetch(`http://${HOST}/api/${route}`, { method: "POST", headers, body: JSON.stringify(body) }); if (!r.ok) throw new Error(`${route} ${r.status}`); return r.json(); };
  await post("patient-assessments", BASE); await fetch(`http://${HOST}/qa/chat/good`);
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: WIDTH, height: WIDTH < 500 ? 760 : 900 } });
    await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
    const page = await context.newPage(); page.setDefaultTimeout(15000);
    const errors = []; page.on("pageerror", (e) => errors.push(e.message)); page.on("console", (m) => { if (m.type() === "error" && !/status of 404/.test(m.text())) errors.push(m.text()); });
    await page.goto("http://localhost:5173/"); await page.fill('input[type="email"]', PATIENT); await page.locator('input[type="password"]').first().fill(password);
    await page.locator('button[type="submit"]').click(); await page.getByLabel("Open Virtual Care Navigator").waitFor(); await page.waitForTimeout(1200);
    await page.getByLabel("Open Virtual Care Navigator").click();
    const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" }), cards = drawer.getByRole("article", { name: "What-if result" });
    const ask = async (text) => { await drawer.getByLabel("Message the Virtual Care Navigator").fill(text); await drawer.getByLabel("Send message").click(); await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]')); await page.waitForTimeout(250); };
    const fresh = async () => { const button = drawer.getByLabel("New chat"); if (await button.isEnabled()) { await button.click(); await drawer.getByRole("button", { name: "Start new chat" }).click(); } };
    const shot = (name) => page.screenshot({ path: path.join(SHOTS, `${name}_${WIDTH}.png`) });

    const length = (card, name) => card.locator(`[data-bar="${name}"]`).evaluate((bar) => (bar.getBoundingClientRect().width / bar.parentElement.getBoundingClientRect().width) * 100);
    const starts = [];
    for (const item of CASES) {
      await fresh(); await ask(item.ask);
      const card = cards.last(), said = await card.innerText(), thread = (await drawer.innerText()).split(item.ask).pop();
      const expected = await post("patient-assessments/simulate", { baseline: BASE, scenario: { ...BASE, ...item.scenario } });
      check(`${item.name}: title and both figures`, item.title.test(said) && (await card.locator("[data-scenario-label]").innerText()) === pct(expected.scenario.risk_percentage) && said.includes(pct(expected.baseline.risk_percentage)), said);
      await card.getByRole("group", { name: "Adjust this what-if" }).locator("button").first().waitFor();
      check(`${item.name}: tone ${item.tone}`, (await card.locator("[data-tone]").getAttribute("data-tone")) === item.tone);
      const now = await length(card, "now"), next = await length(card, "next"); starts.push(now);
      check(`${item.name}: the bars are the estimates out of 100`, Math.abs(now - Math.round(expected.baseline.risk_percentage)) < 0.6 && Math.abs(next - Math.round(expected.scenario.risk_percentage)) < 0.6, [now, next]);
      const lines = thread.split("\n").map((line) => line.trim()).filter((line) => line.length > 25);
      check(`${item.name}: nothing is said twice, no dashboard`, new Set(lines).size === lines.length && thread.split("10-year chance").length === 2 && !/High risk|out of 100|What moves your score/.test(thread), thread);
      if (item.name === "unsafe") check("unsafe: the warning comes first, and nothing to work towards", /not a target to aim for/.test(said) && !/How do I get there/.test(said) && said.indexOf("not a target") < said.indexOf("150/92"), said);
      const box = await card.boundingBox(); if (item.name === "two-changes" && WIDTH < 500) check("two changes on a phone: at most 460 px high", box.height <= 460, box.height);
      console.log(`     ${item.name}: card ${Math.round(box.width)} x ${Math.round(box.height)} px`);
      check(`${item.name}: nothing sticks out sideways`, await card.evaluate((el) => el.scrollWidth <= el.clientWidth && [...el.querySelectorAll("*")].every((n) => n.getBoundingClientRect().right <= el.getBoundingClientRect().right + 1)));
      await card.scrollIntoViewIfNeeded(); await shot(item.name);
    }

    check("the same estimate now is the same length on every card", Math.max(...starts) - Math.min(...starts) < 0.1, starts);

    // Adjusting: what may be asked about follows the result, also when no warning is shown
    const settled = async (card) => { await page.waitForTimeout(300); await card.locator('[aria-busy="false"]').first().waitFor(); };
    const how = (card) => card.getByRole("button", { name: "How do I get there?" }).count(), press = async (card, name) => { await card.getByRole("button", { name, exact: true }).click(); await settled(card); };
    const tone = (card) => card.locator("[data-tone]").getAttribute("data-tone"), adjust = (card, name) => card.getByRole("button", { name, exact: true }).waitFor();
    const caveat = async (card) => /less accurate at higher risk levels/.test(await card.innerText()), height = async (card) => Math.round((await card.boundingBox()).height);
    const show = async (card, name, block = "end") => { await card.evaluate((el, where) => el.scrollIntoView({ block: where }), block); await page.waitForTimeout(100); await shot(name); };
    await fresh(); await ask(CASES[3].ask); let card = cards.last(); await adjust(card, "Lower the bottom number by 5");
    check("a higher estimate: no invitation to reach it", (await how(card)) === 0 && !/How do I get there/.test(await drawer.innerText()));
    await press(card, "Raise the bottom number by 5"); check("adjusted but still higher: still none", (await tone(card)) === "higher" && (await how(card)) === 0); await show(card, "adjusted-higher");
    await press(card, "Lower the bottom number by 5"); await press(card, "Lower the bottom number by 5"); await press(card, "Lower the bottom number by 5"); check("back under the cut-off, but above the check-in: still none", (await tone(card)) === "neutral" && (await how(card)) === 0, await card.innerText());
    await press(card, "Lower the bottom number by 5"); await press(card, "Lower the bottom number by 5"); check("below the check-in: offered, though the estimate is the same", (await tone(card)) === "neutral" && (await how(card)) === 1, await card.innerText());
    await fresh(); await ask(CASES[2].ask); card = cards.last(); await adjust(card, "Raise weight by 2 kg");
    check("a healthy change that leaves the estimate alone can be asked about", (await tone(card)) === "neutral" && (await how(card)) === 1);
    for (let i = 0; i < 2; i += 1) await press(card, "Raise weight by 2 kg");
    check("the same estimate by gaining weight can't", (await tone(card)) === "neutral" && /82 → 84 kg/.test(await card.innerText()) && (await how(card)) === 0, await card.innerText());

    // Two changes: adjusted, Reset
    await fresh(); await ask(CASES[1].ask); card = cards.last(); await adjust(card, "Lower weight by 2 kg"); const first = await card.locator("[data-scenario-label]").innerText(), plain = await height(card);
    const place = () => card.getByRole("button", { name: "Lower weight by 2 kg" }).evaluate((el) => Math.round(el.getBoundingClientRect().top)); const places = [await place()];
    for (let i = 0; i < 4; i += 1) { await press(card, "Lower weight by 2 kg"); places.push(await place()); }
    check("the button stays under the finger, also when a warning appears above it", /Large weight change/.test(await card.innerText()) && Math.max(...places) - Math.min(...places) <= 2, places);
    const inView = (locator) => locator.evaluate((el) => { const box = el.getBoundingClientRect(), thread = el.closest("[data-steady-scroll]").getBoundingClientRect(); return box.top >= thread.top - 1 && box.bottom <= thread.bottom + 1; });
    const pointer = card.getByRole("button", { name: /^Warning: Large weight change/ });
    check("a warning that appears while adjusting is named next to the controls, in view", (await pointer.count()) === 1 && (await inView(pointer)));
    await show(card, "adjusted"); if (await pointer.count()) { await pointer.click(); await page.waitForTimeout(500); check("and leads to its full text", await inView(card.getByText(/Losing 10 kg is more than 10%/))); await show(card, "adjusted-warning", "start"); }
    if (WIDTH < 500) check("on a phone the actions stay on one line", await card.evaluate((el) => new Set([...el.querySelectorAll("button")].filter((b) => /^(How do I|Why|More|Reset)/.test(b.innerText)).map((b) => Math.round(b.getBoundingClientRect().top))).size === 1));
    check("adjusted to 72 kg: a lower estimate, and Reset appears", /82 → 72 kg/.test(await card.innerText()) && (await tone(card)) === "lower" && (await card.getByRole("button", { name: "Reset" }).count()) === 1 && (await card.locator("[data-scenario-label]").innerText()) !== first, await card.innerText());
    await press(card, "Reset"); check("Reset: as it was", (await card.locator("[data-scenario-label]").innerText()) === first && /82 → 80 kg/.test(await card.innerText()) && (await height(card)) === plain, await card.innerText()); await show(card, "reset");

    // The parts behind a tap: one at a time
    const toggle = (name) => card.getByRole("button", { name }); await toggle("Why this changed").click(); const why = await card.innerText();
    check("why: the reason for the weight, and each change on its own", /For weight, this score only changes/.test(why) && /Weight only\s+No change on this score/.test(why) && /Smoking only\s+12 percentage points lower/.test(why) && /How the score works/.test(why) && /Limits of this estimate/.test(why) && /Your individual risk may differ/.test(why), why);
    await show(card, "open-why");
    await toggle("More").click(); check("opening one part closes the other", (await toggle("Why this changed").getAttribute("aria-expanded")) === "false" && (await toggle("More").getAttribute("aria-expanded")) === "true"); await show(card, "open-more");
    const targets = await card.evaluate((el) => [...el.querySelectorAll("button, select")].map((b) => b.getBoundingClientRect().height)); check("every control is at least 44 px high", targets.every((value) => value >= 43.5), targets);
    await card.getByRole("button", { name: "Remove the weight change" }).click(); await settled(card); check("removing a change keeps its control, without a message", /^Quit smoking$/m.test(await card.innerText()) && (await card.getByRole("button", { name: "Lower weight by 2 kg" }).count()) === 1, await card.innerText());
    await press(card, "Reset"); await toggle("More").click();

    // Three changes, several results in a row, and the caveat while the estimate now is high
    await ask("What if I also get my cholesterol to 190?"); card = cards.last(); await card.getByRole("button", { name: "Adjust these changes" }).waitFor();
    check("36% to under 20%: the caveat is there", (await caveat(card)) && Number((await card.locator("[data-scenario-label]").innerText()).replace("%", "")) < 20); await show(card, "three-changes");
    const figure = await card.locator("[data-scenario-label]").innerText(); await toggle("More").click(); await card.getByRole("button", { name: "Remove the weight change" }).click(); await settled(card);
    check("adjusted: the caveat stays, and the estimate without the weight is the same", (await caveat(card)) && (await card.locator("[data-scenario-label]").innerText()) === figure, await card.innerText()); await press(card, "Reset"); await toggle("More").click();
    await ask("Which change should I start with?");
    const all = await cards.count(), earlier = cards.first();
    check("no question is offered on the card and next to the message box", await drawer.evaluate((el) => { const names = [...el.querySelectorAll("button")].map((b) => b.innerText.trim()).filter((name) => name.endsWith("?")); return new Set(names).size === names.length; }));
    check("earlier results stay, compact and without live controls", all >= 2 && !/How do I get there|Adjust/.test(await earlier.innerText()) && (await earlier.getByRole("group", { name: "Adjust this what-if" }).count()) === 0 && (await earlier.getByRole("button", { name: "Compare" }).count()) === 1, await earlier.innerText());
    check("a long title pushes the line below it down", await cards.last().evaluate((el) => { const title = el.querySelector("h3").getBoundingClientRect(), line = [...el.querySelectorAll("p")].find((p) => /10-year chance/.test(p.textContent)).getBoundingClientRect(); return title.bottom <= line.top + 1; }));
    await shot("several-end"); await show(cards.nth(all - 1), "several");
    await drawer.locator("button").filter({ hasText: "How do I get there?" }).first().click(); await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]'));
    check("the main action still asks", /How do I get there\?/.test(await drawer.innerText()));
    check("no page errors, no sideways scroll", errors.length === 0 && (await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)), errors);
  } finally { await browser.close(); }
  console.log(failed ? `${failed} FAILED` : "ALL PASSED"); process.exit(failed ? 1 : 0);
})().catch((error) => { console.log("STOPPED", error.message.slice(0, 700)); process.exit(1); });
