// The what-if editor: no typing, no AI, one tap from any page; its result can be shown in the chat and built on.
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
    const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" }), editor = drawer.getByRole("region", { name: "Try a what-if" });
    const tryIt = drawer.getByRole("button", { name: "Try a what-if", exact: true }), box = drawer.getByLabel("Message the Virtual Care Navigator");
    const open = async () => { if (!(await drawer.isVisible())) await page.getByLabel("Open Virtual Care Navigator").click(); await drawer.waitFor(); };
    const settled = async () => { await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]')); };
    const scored = async () => { await page.waitForTimeout(300); await editor.locator('[aria-busy="false"]').first().waitFor(); };
    const press = async (name) => { await editor.getByRole("button", { name }).click(); await scored(); };
    const figure = () => editor.locator("[data-scenario-label]").innerText();
    const ask = async (text) => { await box.fill(text); await drawer.getByLabel("Send message").click(); await settled(); };

    // No check-in yet
    await open(); await tryIt.click();
    await editor.getByText("Take your risk assessment first").waitFor();
    check("no check-in: says so, offers the assessment, shows no number", (await editor.getByRole("button", { name: "Open Risk Explorer" }).count()) === 1 && !/\d%/.test(await editor.innerText()), await editor.innerText());

    // One tap from an open chat
    await api("patient-assessments", BASE); await page.reload(); await page.waitForTimeout(1500); await open();
    const size = await tryIt.boundingBox();
    check("the button is in view and big enough", size.height >= 44 && size.y + size.height <= page.viewportSize().height, size);
    await box.fill("half a question"); await tryIt.click(); await editor.getByText("Blood sugar").first().waitFor();
    let text = await editor.innerText();
    check("all five controls after one tap, with the check-in date", ["Smoking", "Weight", "Blood pressure", "Cholesterol", "Blood sugar"].every((name) => text.includes(name)) && /check-in of \d+ \w+ 20\d\d/.test(text), text);
    check("nothing is changed yet", /Change something below/.test(text) && (await editor.locator("[data-scenario-label]").count()) === 0 && (await editor.getByRole("button", { name: "Show in chat" }).isDisabled()));
    await page.screenshot({ path: path.join(SHOTS, `editor_${WIDTH}_start.png`) });

    // Same figures as the simulator
    await press("Quit"); await press("Lower weight by 2 kg");
    let expected = await api("patient-assessments/simulate", { baseline: BASE, scenario: { ...BASE, smoking_status: "no", cigarettes_per_day: undefined, weight: 80 } });
    text = await editor.innerText();
    check("the estimate is the simulator's", (await figure()) === pct(expected.scenario.risk_percentage) && text.includes(pct(expected.baseline.risk_percentage)), [await figure(), expected.scenario]);
    check("the check-in's value stays in view", /your check-in: 82 kg/.test(text), text);
    await page.screenshot({ path: path.join(SHOTS, `editor_${WIDTH}_changed.png`) });
    // A slow answer: the last result must not stand in for the new changes
    let release; const slow = () => page.route("**/patient-assessments/simulate", async (route) => { await new Promise((r) => { release = r; }); await route.continue(); });
    const seen = async (root) => (await root.innerText()).replace(/your check-in[^\n]*/g, "");
    const old = await figure(); await slow(); await editor.getByRole("button", { name: "Lower cholesterol by 10 mg/dL" }).click(); await page.waitForTimeout(500);
    text = await seen(editor);
    check("while calculating: says so, keeps now, hides the last result", /Calculating/.test(text) && text.includes(pct(expected.baseline.risk_percentage)) && !text.includes(old) && !/percentage points|No change|out of 100 people|\bHigh\b|\bModerate\b/.test(text), text);
    check("while calculating: pin, show and ask are off", (await Promise.all(["Pin scenario", "Show in chat", "Ask AI how to reach this"].map((name) => editor.getByRole("button", { name }).isDisabled()))).every(Boolean));
    await page.screenshot({ path: path.join(SHOTS, `editor_${WIDTH}_calculating.png`) });
    release(); await editor.locator("[data-scenario-label]").waitFor(); check("then the new result shows", !/Calculating/.test(await editor.innerText())); await page.unroute("**/patient-assessments/simulate");
    await press("Undo the cholesterol change");
    await press("Undo the weight change");
    check("undo takes back one change only", !/your check-in: 82 kg/.test(await editor.innerText()) && (await editor.getByRole("button", { name: "Undo the smoking change" }).count()) === 1);
    check("no sideways scrolling", await editor.evaluate((el) => el.scrollWidth <= el.clientWidth));

    // Closing keeps both drafts, and focus comes back
    await page.keyboard.press("Escape"); await editor.waitFor({ state: "detached" });
    check("Escape closes it; focus is back on the button; the typed text is still there", (await tryIt.evaluate((el) => el === document.activeElement)) && (await box.inputValue()) === "half a question");
    const before = await tryIt.click().then(scored).then(figure);
    check("opening again continues where it was", /\d%/.test(before) && (await editor.getByRole("button", { name: "Undo the smoking change" }).count()) === 1, before);

    // Unsafe values
    for (let i = 0; i < 7; i += 1) await editor.getByRole("button", { name: "Raise the top number by 5" }).click(); await scored();
    text = await editor.innerText();
    check("unsafe values: warned about at the top, never a goal", /not a target to aim for/.test(text) && (await editor.getByRole("button", { name: "Ask AI how to reach this" }).isDisabled()), text.slice(0, 500));
    await page.screenshot({ path: path.join(SHOTS, `editor_${WIDTH}_unsafe.png`) });
    await slow(); await editor.getByRole("button", { name: "Lower the top number by 5" }).click(); await page.waitForTimeout(500);
    check("while calculating: the last warning is hidden", !/not a target to aim for/.test(await editor.innerText())); release(); await scored(); await page.unroute("**/patient-assessments/simulate");
    await press("Undo the blood pressure change");

    // Scoring outage
    await page.route("**/patient-assessments/simulate", (route) => route.fulfill({ status: 503, body: "{}" }));
    await editor.getByRole("button", { name: "Lower cholesterol by 10 mg/dL" }).click(); await editor.getByText("Can't be worked out right now").waitFor();
    check("scoring down: no number for the change, changes kept", (await editor.locator("[data-scenario-label]").count()) === 0 && /230 mg\/dL/.test(await editor.innerText()));
    await page.unroute("**/patient-assessments/simulate"); await press("Try again"); await press("Undo the cholesterol change");

    // Pin, show in chat, build on it
    await press("Pin scenario"); check("pinning says so", /1 of 3 pinned/.test(await editor.innerText()));
    check("no chat request so far: no AI in the editor", chats.length === 0, chats);
    const shown = await figure(); await editor.getByRole("button", { name: "Show in chat" }).click(); await editor.waitFor({ state: "detached" });
    const card = drawer.getByRole("article", { name: "What-if result" }).last();
    check("the result is in the chat with the same figure, still without a request", (await card.locator("[data-scenario-label]").innerText()) === shown && chats.length === 0, await card.innerText());
    await page.screenshot({ path: path.join(SHOTS, `editor_${WIDTH}_in_chat.png`) });
    await qa("chat/good"); await ask("why?");
    const last = (await drawer.innerText()).split("why?").pop();
    check("'why?' as the first message explains what was tried", /Quitting smoking lowers your estimate/.test(last) && !/not sure what/.test(last), last);
    await ask("What if I also get my cholesterol to 190?");
    expected = await api("patient-assessments/simulate", { baseline: BASE, scenario: { ...BASE, smoking_status: "no", cigarettes_per_day: undefined, total_cholesterol: 190 } });
    check("a typed 'also' builds on it", (await card.locator("[data-scenario-label]").innerText()) === pct(expected.scenario.risk_percentage), await card.innerText());
    await tryIt.click(); await scored(); await editor.getByRole("button", { name: "Ask AI how to reach this" }).click(); await settled();
    check("asking the AI sends exactly these changes, and shows the reply", !(await editor.isVisible()) && JSON.stringify(chats.at(-1).what_if_levers) === '{"smoking":{"action":"quit"}}', chats.at(-1));

    await ask("What if I quit smoking?"); await card.getByRole("button", { name: /Fine-tune/ }).click(); await card.getByRole("button", { name: "Pin scenario" }).waitFor();
    await slow(); await card.getByRole("button", { name: "Lower cholesterol by 10 mg/dL" }).click(); await page.waitForTimeout(500); text = await seen(card);
    check("Fine-tune on a card also hides the last result while calculating", /Calculating/.test(text) && (await card.locator("[data-scenario-label]").count()) === 0 && !/percentage points|out of 100 people/.test(text), text);
    release(); await card.locator("[data-scenario-label]").waitFor(); await page.unroute("**/patient-assessments/simulate");

    // Emergency, newer check-in, nothing saved
    await ask("I have crushing chest pain right now"); check("no what-if button next to emergency advice", (await tryIt.count()) === 0);
    check("nothing was saved", (await history()).items.length === 1 && (await history()).items[0].weight === 82);
    await drawer.getByLabel("New chat").click(); await drawer.getByRole("button", { name: "Start new chat" }).click();
    await tryIt.click(); await editor.getByText("Change something below").waitFor(); check("a new chat clears the changes", true);
    await press("Quit"); await editor.getByLabel("Close the what-if").click();
    await api("patient-assessments", { ...BASE, smoking_status: "no", cigarettes_per_day: undefined, weight: 90 }); await tryIt.click(); await editor.getByText("newer check-in").waitFor(); text = await editor.innerText();
    check("a newer check-in: starts from it, clears the old changes and says so", /90 kg/.test(text) && /says you don't smoke/.test(text) && (await editor.locator("[data-scenario-label]").count()) === 0, text);
    check("no page errors", errors.length === 0, errors);
  } catch (error) { failed += 1; console.log("STOPPED", error.message.slice(0, 900)); } finally { await browser.close(); }
  console.log(failed ? `${failed} FAILED` : "ALL PASSED"); process.exit(failed ? 1 : 0);
})();
