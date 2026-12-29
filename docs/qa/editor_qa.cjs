// The Lifestyle Simulator: the whole chat panel, no typing and no AI; what each change does by itself, back to the chat as it was.
// Needs: a FRESH docs/qa/qa_server.py on 8010 or QA_PORT (in memory, fake AI), server-ml on 8001, vite on 5173. WIDTH=375 for a phone.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const { jsonHeaders } = require("./session.cjs");
const SHOTS = path.join(__dirname, "shots"); fs.mkdirSync(SHOTS, { recursive: true });
const HOST = `localhost:${process.env.QA_PORT || 8010}`, PATIENT = "test.patient@cardioxai.test", WIDTH = Number(process.env.WIDTH || 1280);
const password = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((line) => line.includes(PATIENT)).trim().split(/\s+/)[2];
const BASE = { user_id: "795826f1-d45f-4459-bc04-367b176fbd01", age: 62, sex: "male", height_cm: 170, weight: 82, bp_input_type: "exact", systolic_bp: 150, diastolic_bp: 92,
  cholesterol_input_type: "exact", total_cholesterol: 240, glucose_category: "normal", diabetes_history: "no", smoking_status: "yes",
  cigarettes_per_day: "10_or_more", diagnosed_hypertension: "yes", activity_level: "low", alcohol_intake: "no" };
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 600)}`); };
const qa = (route) => fetch(`http://${HOST}/qa/${route}`);
const api = async (route, body) => { const r = await fetch(`http://${HOST}/api/${route}`, { method: body ? "POST" : "GET", headers: await jsonHeaders(PATIENT, password), body: body && JSON.stringify(body) }); if (!r.ok) throw new Error(`${route} ${r.status}`); return r.json(); };
const history = () => api(`patient-assessments/history/${BASE.user_id}`);
const pct = (value) => `${Math.round(value)}%`;

(async () => {
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: WIDTH, height: WIDTH < 500 ? 667 : 900 } });
    await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
    const page = await context.newPage(); page.setDefaultTimeout(12000);
    const errors = []; page.on("pageerror", (e) => errors.push(e.message));
    const chats = []; page.on("request", (r) => { if (/api\/chatbot\//.test(r.url())) chats.push(JSON.parse(r.postData() || "{}")); });
    await page.goto("http://localhost:5173/");
    await page.fill('input[type="email"]', PATIENT); await page.locator('input[type="password"]').first().fill(password);
    const loaded = page.waitForResponse((r) => /patient-assessments\/history/.test(r.url()));
    await page.locator('button[type="submit"]').click(); await loaded; await page.waitForTimeout(400);
    const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" }), sim = drawer.getByRole("region", { name: "Lifestyle Simulator" });
    const tryIt = drawer.getByRole("button", { name: "Try a what-if", exact: true }), box = drawer.getByLabel("Message the Virtual Care Navigator");
    const cards = drawer.getByRole("article", { name: "What-if result" });
    const open = async () => { if (!(await drawer.isVisible())) await page.getByLabel("Open Virtual Care Navigator").click(); await drawer.waitFor(); };
    const settled = async () => { await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]')); await page.waitForTimeout(150); };
    const scored = async () => { await page.waitForTimeout(300); await sim.locator('[aria-busy="false"]').first().waitFor(); };
    const button = (name) => sim.getByRole("button", { name, exact: typeof name === "string" });
    const press = async (name) => { await button(name).click(); await scored(); };
    const row = (name) => sim.getByRole("listitem").filter({ hasText: new RegExp(`^${name}`) }).getByRole("button").first();
    const expand = async (name) => { if ((await row(name).getAttribute("aria-expanded")) !== "true") await row(name).click(); };
    const figure = () => sim.locator("[data-scenario-label]").innerText(), shot = (name) => page.screenshot({ path: path.join(SHOTS, `sim_${WIDTH}_${name}.png`) });
    const ask = async (text) => { await box.fill(text); await drawer.getByLabel("Send message").click(); await settled(); };
    const simulated = []; page.on("request", (r) => { if (/patient-assessments\/simulate/.test(r.url())) simulated.push(JSON.parse(r.postData())); });
    const simulate = (scenario) => api("patient-assessments/simulate", { baseline: BASE, scenario: { ...BASE, ...scenario } });
    const details = sim.getByRole("button", { name: "See what changed & per-factor impact" }), flat = (line) => line.replace(/\s+/g, " ").trim();
    const unfold = async () => { if ((await details.count()) && (await details.getAttribute("aria-expanded")) !== "true") await details.click(); };
    const table = async () => { await unfold(); return (await sim.locator("tr[data-row]").allInnerTexts()).map(flat); };
    const QUIT = { smoking_status: "no", cigarettes_per_day: undefined };

    // No check-in yet
    await open(); await tryIt.click();
    await sim.getByText("Take your risk assessment first").waitFor();
    check("no check-in: says so, offers the assessment, shows no number", (await button("Open Risk Explorer").count()) === 1 && !/\d%/.test(await sim.innerText()), await sim.innerText());

    // One tap from a chat with a history and a half-typed message
    await api("patient-assessments", BASE); await page.reload(); await page.waitForTimeout(1500); await open();
    await qa("chat/good"); await ask("What is cholesterol?"); await ask("Why does smoking harm the heart?"); await ask("What foods help the heart?");
    const thread = drawer.locator("[data-steady-scroll]").first(); await thread.evaluate((el) => { el.scrollTop = 40; }); await page.waitForTimeout(150);
    const place = await thread.evaluate((el) => el.scrollTop); await box.fill("half a question"); chats.length = 0; await tryIt.click(); await row("Blood sugar").waitFor(); await scored();
    let text = await sim.innerText();
    check("every factor in one line with the saved value, and the check-in date", ["Smoking", "Weight", "Blood pressure", "Cholesterol", "Blood sugar"].every((name) => text.includes(name)) && /82 kg/.test(text) && /150\/92 mmHg/.test(text) && /6\.2 mmol\/L/.test(text) && /check-in \d+ \w+ 20\d\d/.test(text), text);
    check("it takes the whole panel: no message box, no chat header, no conversation", !(await box.isVisible()) && !(await drawer.getByLabel("New chat").isVisible()) && !(await drawer.getByText("half a question").isVisible()) && await sim.evaluate((el) => { const a = el.getBoundingClientRect(), b = el.parentElement.getBoundingClientRect(); return Math.abs(a.width - b.width) <= 2 && Math.abs(a.height - b.height) <= 2; }));
    check("nothing is changed yet", /Change something below/.test(text) && (await sim.locator("[data-scenario-label]").count()) === 0 && (await button("Show in chat").isDisabled()) && (await button("Reset").isDisabled()));
    const reach = new Set(); for (let i = 0; i < 24; i += 1) { await page.keyboard.press("Tab"); reach.add(await page.evaluate(() => { const el = document.activeElement; return el === document.body ? "page" : el.closest('[aria-label="Lifestyle Simulator"]') ? "simulator" : el.closest('[aria-label="Virtual Care Navigator"]') ? "chat" : "page"; })); }
    check("the keyboard never lands in the hidden chat", !reach.has("chat"), [...reach]);
    await shot("start");

    // One change, then two: figures and table from one request each
    await expand("Smoking"); await press("Quit"); let expected = await simulate(QUIT);
    check("one change: the simulator's figure, and no table", (await figure()) === pct(expected.scenario.risk_percentage) && (await details.count()) === 0, await sim.innerText());
    check("a changed factor is marked, and only that one", (await sim.locator("li[data-changed]").count()) === 1 && (await sim.locator("[data-dot]").count()) === 1 && /12 percentage points lower than now/.test(await sim.innerText()));
    await expand("Weight"); check("several factors can be open together", (await row("Smoking").getAttribute("aria-expanded")) === "true" && (await row("Weight").getAttribute("aria-expanded")) === "true");
    const requests = simulated.length; await press("Lower weight by 2 kg"); check("the breakdown starts closed", (await details.getAttribute("aria-expanded")) === "false" && (await sim.locator("tr[data-row]").count()) === 0); expected = await simulate({ ...QUIT, weight: 80 }); let rows = await table();
    const alone = Object.fromEntries(expected.changes.map((change) => [change.lever, pct(change.risk_score_alone * 100)]));
    check("two changes: each one alone, as the score returned them", rows.length === 2 && rows[0].startsWith("Quit smoking") && rows[0].endsWith(alone.smoking) && /^Weight 82 → 80 kg No change on this score/.test(rows[1]) && rows[1].endsWith(alone.weight), rows);
    check("one request filled the whole table", simulated.length === requests + 1, simulated.length - requests);
    text = await sim.innerText(); check("and it says which change counts, and that the other can still matter", /Quitting smoking alone gives the same estimate of 24%\./.test(text) && /can still matter for your health/.test(text) && /82 → 80 kg/.test(text), text);
    await shot("two"); await sim.locator("table").scrollIntoViewIfNeeded(); await shot("table");
    await expand("Cholesterol"); for (let i = 0; i < 6; i += 1) await press("Lower cholesterol by 0.2 mmol/L"); rows = await table(); expected = await simulate({ ...QUIT, weight: 80, total_cholesterol: 193 });
    check("three changes: all of them, and the combined figure is the score's, not a sum", rows.length === 3 && /don't add up/.test(await sim.innerText()) && (await figure()) === pct(expected.scenario.risk_percentage), rows);
    check("no sideways scrolling, and every control is at least 44 px high", await sim.evaluate((el) => el.scrollWidth <= el.clientWidth && [...el.querySelectorAll("[data-steady-scroll]")].every((n) => n.scrollWidth <= n.clientWidth) && [...el.querySelectorAll("button")].every((b) => b.getBoundingClientRect().height >= 43.5)));
    await press("Undo the cholesterol change"); check("undo takes back one change only", (await table()).length === 2 && /6\.2 mmol\/L/.test(await sim.innerText()) && (await button("Undo the smoking change").count()) === 1);

    // A slow answer: the last result must not stand in for the new changes
    let release; const slow = () => page.route("**/patient-assessments/simulate", async (route) => { await new Promise((r) => { release = r; }); await route.fallback(); });
    const old = await figure(); await slow(); await expand("Cholesterol"); await button("Lower cholesterol by 0.2 mmol/L").click(); await page.waitForTimeout(500); text = await sim.innerText();
    check("while calculating: says so, and shows nothing of the last result", /Calculating/.test(text) && !text.includes(old) && !/percentage points|No change on this score|Quitting smoking alone/.test(text), text);
    check("while calculating: nothing can be done with it", (await button("Show in chat").isDisabled()) && (await button("How do I get there?").isDisabled()));
    release(); await sim.locator("[data-scenario-label]").waitFor(); await page.unroute("**/patient-assessments/simulate"); await press("Undo the cholesterol change");

    // Back: the conversation as it was; forward: the changes as they were
    await button(/^Back/).click(); await sim.waitFor({ state: "detached" });
    check("Back: focus, typed text and place in the conversation are kept", (await tryIt.evaluate((el) => el === document.activeElement)) && (await box.inputValue()) === "half a question" && Math.abs((await thread.evaluate((el) => el.scrollTop)) - place) <= 1, [place, await thread.evaluate((el) => el.scrollTop)]);
    check("Back adds nothing to the chat, and no AI was asked", (await cards.count()) === 0 && chats.length === 0, chats);
    await tryIt.click(); await sim.locator("[data-scenario-label]").waitFor(); check("opening again continues where it was", (await table()).length === 2);
    await page.keyboard.press("Escape"); await sim.waitFor({ state: "detached" }); check("Escape goes back too", await tryIt.evaluate((el) => el === document.activeElement)); await tryIt.click(); await sim.locator("[data-scenario-label]").waitFor();

    // Unsafe values, and the controls stay under the finger
    await press("Reset"); check("Reset: the check-in again", /Change something below/.test(await sim.innerText()) && (await button(/^Undo the/).count()) === 0);
    for (const name of ["Smoking", "Weight", "Cholesterol"]) if ((await row(name).getAttribute("aria-expanded")) === "true") await row(name).click(); // measured with one factor open
    await expand("Blood pressure"); const down = button("Lower the top number by 5"), at = () => down.evaluate((el) => Math.round(el.getBoundingClientRect().top)), tops = [await at()];
    for (let i = 0; i < 11; i += 1) await down.click(); await scored(); tops.push(await at()); text = await sim.innerText();
    check("the top number stops above the bottom one", /→ 95\/92/.test(text) && (await down.isDisabled()), text.slice(0, 400));
    for (let i = 0; i < 8; i += 1) await button("Lower the bottom number by 5").click(); for (let i = 0; i < 2; i += 1) await down.click(); await scored(); tops.push(await at()); text = await sim.innerText();
    check("unsafe values: warned about, named next to the controls, never a goal, neutral", /not a target to aim for/.test(text) && (await button(/^Warning: Below a safe blood pressure range/).count()) === 1 && (await button("How do I get there?").isDisabled()) && (await sim.locator("[data-tone]").getAttribute("data-tone")) === "neutral", text.slice(0, 700));
    check("the warning is on screen without scrolling", await button(/^Warning: Below/).evaluate((el) => { const box = el.getBoundingClientRect(), hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2); return el.contains(hit); }));
    check("the controls stay in place when the warning appears", Math.max(...tops) - Math.min(...tops) <= 2, tops); await shot("unsafe");
    await button(/^Warning: Below/).click(); await page.waitForTimeout(500); check("the note leads to the full warning", await sim.getByText(/count as low blood pressure/).evaluate((el) => { const a = el.getBoundingClientRect(), b = el.closest("[data-steady-scroll]").getBoundingClientRect(); return a.top >= b.top - 1 && a.bottom <= b.bottom + 1; }));
    await press("Undo the blood pressure change");

    // Scoring outage
    await page.route("**/patient-assessments/simulate", (route) => route.fulfill({ status: 503, body: "{}" }));
    await expand("Cholesterol"); await button("Lower cholesterol by 0.2 mmol/L").click(); await sim.getByText("Can't be worked out right now", { exact: true }).waitFor();
    check("scoring down: no number for the change, changes kept", (await sim.locator("[data-scenario-label]").count()) === 0 && /6.2 → 6.0 mmol\/L/.test(await sim.innerText()) && (await button("Show in chat").isDisabled()));
    await page.unroute("**/patient-assessments/simulate"); await press("Try again"); await press("Reset");

    // Show in chat, build on it
    await expand("Smoking"); await press("Quit"); const shown = await figure(); await button("Show in chat").click(); await sim.waitFor({ state: "detached" });
    const card = cards.last(); check("Show in chat adds the result once, with the same figure and no request", (await cards.count()) === 1 && (await card.locator("[data-scenario-label]").innerText()) === shown && chats.length === 0, await card.innerText());
    await shot("in_chat"); await ask("why?");
    const last = (await drawer.innerText()).split("why?").pop(); check("'why?' explains what was tried", /Quitting smoking lowers your estimate/.test(last) && !/not sure what/.test(last), last);
    await ask("What if I also get my cholesterol to 190?"); expected = await simulate({ ...QUIT, total_cholesterol: 190 });
    check("a typed 'also' builds on it", (await cards.last().locator("[data-scenario-label]").innerText()) === pct(expected.scenario.risk_percentage), await cards.last().innerText());
    await ask("What if I also lose 2 kg?"); const adjust = cards.last().getByRole("button", { name: "Adjust these changes" }); await adjust.click(); await sim.locator("[data-scenario-label]").waitFor();
    check("opened from a result: its three changes, and the first of them open", (await table()).length === 3 && (await button(/^Undo the/).count()) === 3 && (await row("Smoking").getAttribute("aria-expanded")) === "true");
    await button(/^Back/).click(); check("and back to the button that opened it", await adjust.evaluate((el) => el === document.activeElement)); await adjust.click(); await sim.locator("[data-scenario-label]").waitFor();
    await button("How do I get there?").click(); await settled();
    check("asking the AI sends exactly these changes, and shows the reply", !(await sim.isVisible()) && JSON.stringify(Object.keys(chats.at(-1).what_if_levers).sort()) === '["cholesterol","smoking","weight"]' && chats.at(-1).what_if_levers.cholesterol.mgdl === 190 && !/fine-tuned/.test(await drawer.innerText()), chats.at(-1));

    // Scenario A and B, from the simulator
    const fresh = async () => { await drawer.getByLabel("New chat").click(); await drawer.getByRole("button", { name: "Start new chat" }).click(); };
    const scenarios = async () => { if ((await tab("A").count()) === 0) return []; await unfold(); return [flat(await sim.locator("[data-hero] [data-tone] p").first().innerText()), ...(await sim.locator("[data-breakdown]").evaluateAll((all) => all.map((el) => { const copy = el.cloneNode(true); copy.querySelectorAll(".sr-only").forEach((n) => n.remove()); copy.querySelectorAll("span, h3, td, p").forEach((n) => n.append(" ")); return copy.textContent; }))).map(flat)]; };
    const takeaway = () => sim.locator("[data-takeaway]").innerText();
    const add = button("Compare another scenario"), tab = (name) => sim.getByRole("tab", { name: `Scenario ${name}`, exact: true }), times = async (count, name) => { for (let i = 0; i < count; i += 1) await press(name); };
    const bars = () => sim.locator("[data-bar]").evaluateAll((all) => all.map((bar) => Math.round((bar.getBoundingClientRect().width / bar.parentElement.getBoundingClientRect().width) * 100)));
    await fresh(); await tryIt.click(); await sim.getByText("Change something below").waitFor();
    check("comparing is offered from the start, and waits for a first change", (await add.isVisible()) && (await add.isDisabled()));
    await expand("Smoking"); await press("Quit"); const quitFigure = await figure(); await add.click(); await scored();
    check("the keyboard is on Scenario B after adding it", await tab("B").evaluate((el) => el === document.activeElement));
    check("comparing starts with the breakdown closed, and says what to do", (await details.getAttribute("aria-expanded")) === "false" && (await sim.locator("[data-breakdown]").count()) === 0 && /Change something in Scenario B/.test(await takeaway())); let sc = await scenarios();
    check("Scenario B starts from the check-in, next to A", sc.length === 3 && sc[0] === "Now 36%" && sc[1] === `Scenario A Quit smoking 12 percentage points lower ${quitFigure}` && /^Scenario B Nothing changed yet/.test(sc[2]) && (await tab("B").getAttribute("aria-selected")) === "true" && (await tab("A").getAttribute("aria-selected")) === "false" && (await sim.getByRole("tablist").count()) === 1 && (await sim.getByRole("tabpanel", { name: "Scenario B" }).count()) === 1, sc);
    await expand("Weight"); await times(2, "Lower weight by 2 kg"); const lose = pct((await simulate({ weight: 78 })).scenario.risk_percentage); sc = await scenarios();
    check("B is scored by itself: A's change is not in it", (await figure()) === lose && /Weight 82 → 78 kg/.test(sc[2]) && !/smoking/i.test(sc[2]) && /Quit smoking/.test(sc[1]) && /^Scenario A is lower \(24% vs 36%\)\. Choose what you can keep up/.test(await takeaway()), [sc, await takeaway()]);
    check("three bars: now, A and B, with B marked", (await bars()).join() === "36,24,36" && /^Scenario B/.test(await sim.locator("[data-active-row]").innerText()), await bars()); await shot("compare");
    const asked = simulated.length; await tab("A").click(); await page.waitForTimeout(400);
    check("switching asks nothing, and shows A's own changes", simulated.length === asked && (await figure()) === quitFigure && (await button("Undo the smoking change").count()) === 1 && (await button("Undo the weight change").count()) === 0);
    await expand("Cholesterol"); await times(6, "Lower cholesterol by 0.2 mmol/L"); sc = await scenarios();
    check("editing A leaves B alone", /Cholesterol 6.2 → 5.0/.test(sc[1]) && /^Scenario B Weight 82 → 78 kg No change on this score 36%/.test(sc[2]), sc);
    check("the button says which one goes to the chat", (await button("Show A in chat").count()) === 1); await details.scrollIntoViewIfNeeded(); await shot("compare_table");
    await tab("A").focus(); await page.keyboard.press("ArrowRight"); await page.waitForTimeout(200); check("arrow keys move between the scenarios", (await tab("B").getAttribute("aria-selected")) === "true" && (await tab("B").evaluate((el) => el === document.activeElement)) && (await button("Show B in chat").count()) === 1); await page.keyboard.press("ArrowLeft");
    await button(/^Back/).click(); await tryIt.click(); await tab("A").waitFor(); await scored(); await page.waitForTimeout(1200);
    check("closing and opening keeps both", (await scenarios()).join() === sc.join(), await scenarios());
    await tab("B").click(); await press("Reset"); sc = await scenarios(); check("Reset clears B only", /Cholesterol 6.2 → 5.0/.test(sc[1]) && /Nothing changed yet/.test(sc[2]), sc);
    // An unsafe one is named, and is not called the better one
    await expand("Blood pressure"); for (let i = 0; i < 8; i += 1) await button("Lower the bottom number by 5").click(); for (let i = 0; i < 13; i += 1) await button("Lower the top number by 5").click(); await scored(); text = await sim.innerText(); sc = await scenarios();
    check("an unsafe scenario is named as such, and no estimate is called lower", /Scenario B is outside a safe range/.test(await takeaway()) && !/is lower/.test(await takeaway()) && /Below a safe blood pressure range/.test(sc[2]) && !/Below a safe/.test(sc[1]) && (await button("How do I get there?").isDisabled()), text.slice(0, 900)); await shot("compare_unsafe"); await tab("A").click(); check("and it stays marked while A is edited", /warning: Below a safe/.test(await sim.locator("[data-hero]").evaluate((el) => el.textContent))); await tab("B").click();
    await button("Remove B").click(); await scored();
    check("removing B keeps A, and comparing can start again", (await scenarios()).length === 0 && (await add.isEnabled()) && /6.2 → 5.0 mmol\/L/.test(await sim.innerText()) && (await add.evaluate((el) => el === document.activeElement)));
    await add.click(); await expand("Weight"); await press("Lower weight by 2 kg"); await tab("A").click(); await button("Remove B").click(); await scored();
    check("B can be removed while A is edited", (await scenarios()).length === 0 && /6.2 → 5.0 mmol\/L/.test(await sim.innerText()) && !/→ 80 kg/.test(await sim.innerText()) && (await button("Show in chat").isEnabled()), await sim.innerText());
    check("no sideways scrolling", await sim.evaluate((el) => [...el.querySelectorAll("[data-steady-scroll]")].every((n) => n.scrollWidth <= n.clientWidth)));
    // The chosen one goes to the chat, and follow-ups are about it
    await press("Reset"); await expand("Smoking"); await press("Quit"); await add.click(); await expand("Cholesterol"); await times(6, "Lower cholesterol by 0.2 mmol/L"); chats.length = 0;
    await button("Show B in chat").click(); await sim.waitFor({ state: "detached" }); const said = () => cards.last().innerText();
    check("B goes to the chat, once, without a request", (await cards.count()) === 1 && /Cholesterol 6.2 → 5.0 mmol\/L/.test(await said()) && !/Quit smoking/.test(await said()) && chats.length === 0, await said());
    await ask("What if I also lose 2 kg?"); check("a follow-up builds on B, not on A", /Cholesterol 6.2 → 5.0/.test(await said()) && /82 → 80 kg/.test(await said()) && !/Quit smoking/.test(await said()), await said());

    // Two questions in the chat, then Compare
    await fresh(); await ask("What if I quit smoking?"); await ask("What if I lose 12 kg?"); chats.length = 0;
    await cards.last().getByRole("button", { name: "Compare" }).click(); await tab("B").waitFor(); await scored(); await page.waitForTimeout(1200); const startClosed = (await details.getAttribute("aria-expanded")) === "false"; sc = await scenarios(); const ten = pct((await simulate({ weight: 70 })).scenario.risk_percentage);
    check("Compare in the chat: the last two results, ready to read", /^Scenario A Quit smoking/.test(sc[1]) && sc[1].endsWith("24%") && /^Scenario B Weight 82 → 70 kg/.test(sc[2]) && sc[2].includes(ten) && startClosed && /^Both give the same estimate \(24%\)/.test(await takeaway()) && chats.length === 0, [sc, (await sim.innerText()).slice(0, 900)]);
    check("it opens at the comparison: the bars and the conclusion are on screen, no factor is open", (await sim.locator("[data-takeaway]").evaluate((el) => { const view = el.closest("[data-steady-scroll]").getBoundingClientRect(), box = el.getBoundingClientRect(); return box.top >= view.top - 1 && box.bottom <= view.bottom + 1; })) && (await sim.locator('li button[aria-expanded="true"]').count()) === 0);
    check("each keeps its own warning", !/Large weight change/.test(sc[1]) && /Large weight change/.test(sc[2]), sc); await shot("compare_from_chat"); await button(/^Back/).click();
    check("and back to its Compare button", await cards.last().getByRole("button", { name: "Compare" }).evaluate((el) => el === document.activeElement));

    // The same by keyboard only
    await fresh(); await box.focus();
    const key = async (match) => { for (let i = 0; i < 45; i += 1) { const name = await page.evaluate(() => (document.activeElement.getAttribute("aria-label") || document.activeElement.innerText || "").replace(/\s+/g, " ").trim()); if (match.test(name)) { await page.keyboard.press("Enter"); await page.waitForTimeout(300); if (await sim.isVisible()) await sim.locator('[aria-busy="false"]').first().waitFor(); return true; } await page.keyboard.press("Tab"); } return false; };
    const steps = [await key(/^Try a what-if$/)]; await row("Smoking").waitFor(); steps.push(await key(/^Quit$/)); await scored(); await page.keyboard.press("Escape"); await sim.waitFor({ state: "detached" });
    check("keyboard: open, quit smoking, go back", steps.every(Boolean) && (await tryIt.evaluate((el) => el === document.activeElement)), steps);
    await page.keyboard.press("Enter"); await sim.locator("[data-scenario-label]").waitFor(); const more = [await key(/^Compare another scenario$/), await key(/^Weight 82 kg$/), await key(/^Lower weight by 2 kg$/), await key(/^Show B in chat$/)]; await page.waitForTimeout(500);
    check("keyboard: compare, change B and show it in the chat", more.every(Boolean) && (await cards.count()) === 1 && /Weight 82 → 80 kg/.test(await said()), more);

    // Emergency, newer check-in, nothing saved
    await ask("I have crushing chest pain right now"); check("no what-if button next to emergency advice", (await tryIt.count()) === 0);
    check("nothing was saved", (await history()).items.length === 1 && (await history()).items[0].weight === 82);
    await fresh();
    await tryIt.click(); await sim.getByText("Change something below").waitFor(); check("a new chat clears the changes", (await button(/^Undo the/).count()) === 0);
    await expand("Smoking"); await press("Quit"); await button(/^Back/).click();
    await api("patient-assessments", { ...BASE, smoking_status: "no", cigarettes_per_day: undefined, weight: 90 }); await tryIt.click(); await sim.getByText("newer check-in").waitFor(); text = await sim.innerText();
    check("a newer check-in: starts from it, clears the old changes and says so", /90 kg/.test(text) && /You don't smoke/.test(text) && (await sim.locator("[data-scenario-label]").count()) === 0, text);
    check("no page errors", errors.length === 0, errors);
  } catch (error) { failed += 1; console.log("STOPPED", error.message.slice(0, 900)); } finally { await browser.close(); }
  console.log(failed ? `${failed} FAILED` : "ALL PASSED"); process.exit(failed ? 1 : 0);
})();
