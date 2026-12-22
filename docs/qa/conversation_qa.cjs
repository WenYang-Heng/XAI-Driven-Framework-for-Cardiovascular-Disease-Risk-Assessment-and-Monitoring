// The chat as a conversation: a plan and a result are talked through with what was said before; a wrong number brings back the record.
// Needs: a FRESH docs/qa/qa_server.py on 8010 or QA_PORT (in memory, fake AI), server-ml on 8001, vite on 5173.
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
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 700)}`); };
const qa = (route) => fetch(`http://${HOST}/qa/${route}`);
const save = async (changes) => { const r = await fetch(`http://${HOST}/api/patient-assessments`, { method: "POST", headers: await jsonHeaders(PATIENT, password), body: JSON.stringify({ ...BASE, ...changes }) }); if (!r.ok) throw new Error(`assessment ${r.status}`); return (await r.json()).prediction.risk_score; };

(async () => {
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
    const page = await context.newPage(); page.setDefaultTimeout(15000);
    const errors = []; page.on("pageerror", (e) => errors.push(e.message));
    await save({}); await qa("chat/good");
    await page.goto("http://localhost:5173/");
    await page.fill('input[type="email"]', PATIENT); await page.locator('input[type="password"]').first().fill(password);
    const loaded = page.waitForResponse((r) => /patient-assessments\/history/.test(r.url()));
    await page.locator('button[type="submit"]').click(); await loaded; await page.waitForTimeout(500);
    const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" });
    const open = async () => { if (!(await drawer.isVisible())) await page.getByLabel("Open Virtual Care Navigator").click(); await drawer.waitFor(); };
    const close = async () => { if (await drawer.isVisible()) await drawer.getByLabel("Close chatbot").click(); };
    const settled = async () => { await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]')); };
    const ask = async (text) => { await open(); await drawer.getByLabel("Message the Virtual Care Navigator").fill(text); await drawer.getByLabel("Send message").click(); await settled(); return (await drawer.innerText()).split(text).pop(); };
    const press = async (name) => { await drawer.getByRole("button", { name, exact: true }).last().click(); await settled(); return (await drawer.innerText()).split(name).pop(); };
    const heard = async () => (await qa("last-chat")).json();
    const nav = (name) => page.locator("aside, nav").getByRole("button", { name }).first().click();
    const refused = /I can only help with your CVD|I'm not sure what you'd like more about/;

    const api = async (route, body) => { const r = await fetch(`http://${HOST}/api/${route}`, { method: "POST", headers: await jsonHeaders(PATIENT, password), body: JSON.stringify(body) }); if (!r.ok) throw new Error(`${route} ${r.status} ${await r.text()}`); return r.json(); };
    const history = await (await fetch(`http://${HOST}/api/patient-assessments/history/${BASE.user_id}`, { headers: await jsonHeaders(PATIENT, password) })).json();
    await api("action-plans/generate", { assessment_id: history.items[0].assessment_id, user_id: BASE.user_id, regenerate: false, preferences: { time_per_day: "15-20", main_barriers: ["busy"], readiness: "somewhat_ready", diets: [] } });
    await page.reload(); await page.waitForTimeout(1500); await nav("Action Plan"); await page.locator("article").first().waitFor();
    const context_ = async () => JSON.parse((await heard()).input[1].content).page_context; const links = () => drawer.getByRole("button", { name: /Book a session|Set a reminder|View Action Plan/ });

    await ask("How can I improve my BMI?");
    let before = 0; let text = await ask("what can you explain about my action plan");
    let sent = (await heard()).input; let facts = await context_();
    check("the plan is explained, not listed", /Stopping smoking helps/.test(text) && !/most important first/.test(text), text);
    check("the AI gets the BMI question before it", sent.some((item) => item.role === "user" && item.content === "How can I improve my BMI?"), sent.slice(2));
    check("the AI gets the saved actions, and that they are on the screen", facts.patient.saved_actions_most_important_first.length >= 3 && /do not list it again/.test(facts.already_on_their_screen), facts);
    check("no booking button because of the word doctor, none for the open page", (await links().count()) === 0, await links().allInnerTexts());
    await page.screenshot({ path: path.join(SHOTS, "conversation.png") });
    const offered = drawer.getByRole("list", { name: "Suggested questions" }).getByRole("listitem"); let names = await offered.evaluateAll((items) => items.map((item) => item.innerText));
    check("three next questions are offered for the plan", names.length === 3 && /^Which action helps/.test(names[0]), names);
    await qa("chat/suggests"); text = await ask("why is the walk in my plan?"); names = await offered.evaluateAll((items) => items.map((item) => item.innerText));
    check("the AI's own next questions are offered, its line is hidden, the medicine one is dropped", names[0] === "What's an easier version?" && !names.some((name) => /tablets/.test(name)) && !/\[\[|\|/.test(text.split("What's an easier")[0]), [names, text]);
    await page.screenshot({ path: path.join(SHOTS, "suggestions.png") });
    const row = drawer.getByRole("list", { name: "Suggested questions" }), inView = async () => { const a = await offered.last().boundingBox(), b = await row.boundingBox(); return a.x >= b.x - 1 && a.x + a.width <= b.x + b.width + 1; }; const more = drawer.getByRole("button", { name: "More suggestions" });
    check("one row, in full, big enough to press", (await offered.evaluateAll((items) => new Set(items.map((item) => Math.round(item.getBoundingClientRect().top))).size)) === 1 && (await offered.first().boundingBox()).height >= 44 && !(await inView()) && (await more.count()) === 1);
    for (let i = 0; i < 4 && (await more.count()); i += 1) { await more.click(); await page.waitForTimeout(500); } check("the arrow reaches the last one, then goes away", (await inView()) && (await more.count()) === 0); await page.screenshot({ path: path.join(SHOTS, "suggestions_end.png") });
    await drawer.getByRole("button", { name: "Earlier suggestions" }).click(); await page.waitForTimeout(600); await row.hover(); await page.mouse.wheel(0, 2000); await page.waitForTimeout(300); check("the mouse wheel reaches it too", await inView());
    before = (await heard()).replies; await offered.first().click(); await settled(); check("pressing one asks it, still about the plan", (await heard()).replies === before + 1 && !!(await context_()).patient?.saved_actions_most_important_first, (await heard()).input.at(-1)); await qa("chat/good");
    await ask("that one is too hard for me"); check("the next message is still about the plan", !!(await context_()).patient.saved_actions_most_important_first);
    before = (await heard()).replies; text = await ask("Show me my plan");
    check("asking to see it lists it at once, with no request", /most important first/.test(text) && (await heard()).replies === before, text);
    await qa("chat/numbers"); text = await ask("explain my plan"); check("a wrong number brings back the saved plan", /most important first/.test(text) && !/60%/.test(text), text);
    await qa("chat/down"); text = await ask("explain my plan please"); check("with the AI down the saved plan is shown", /most important first/.test(text), text);
    // ---- scrolling over the chat never moves the page behind it
    await page.setViewportSize({ width: 1280, height: 600 }); const pageTop = () => page.evaluate(() => window.scrollY); const list = drawer.locator(".overflow-y-auto").first(); const listTop = () => list.evaluate((node) => node.scrollTop);
    await page.evaluate(() => window.scrollTo(0, 200)); await page.waitForTimeout(200); const start = await pageTop(), moved = [];
    for (const [name, target] of [["messages", list], ["header", drawer.locator("header")], ["text box", drawer.getByLabel("Message the Virtual Care Navigator")]]) for (const step of [-1500, 1500, 1500, -300, 3000]) { await target.hover({ position: { x: 60, y: 15 }, force: true }); await page.mouse.wheel(0, step); await page.waitForTimeout(150); if (Math.abs((await pageTop()) - start) > 1) moved.push([name, step, await pageTop()]); }
    check("scrolling in the chat does not scroll the page", start > 100 && moved.length === 0, [start, moved]);
    await list.hover({ position: { x: 60, y: 15 }, force: true }); await page.mouse.wheel(0, 5000); await page.waitForTimeout(200); const low = await listTop(); await page.mouse.wheel(0, -200); await page.waitForTimeout(250); check("the messages themselves still scroll", low > 0 && (await listTop()) < low, [low, await listTop()]);
    await page.mouse.move(400, 300); await page.mouse.wheel(0, 200); await page.waitForTimeout(250); check("the page still scrolls outside the chat", (await pageTop()) > start, await pageTop());
    await page.setViewportSize({ width: 1280, height: 900 });
    await close(); const seen = {};
    for (const name of ["Risk Explorer", "Action Plan", "Reminders", "Appointments"]) { await nav(name); await page.waitForTimeout(500); await open(); seen[name] = (await offered.evaluateAll((items) => items.map((item) => item.innerText))).slice(0, 2); if (name === "Reminders") await page.screenshot({ path: path.join(SHOTS, "suggestions_reminders.png") }); await close(); }
    check("each page offers its own questions, also in a chat that is under way", Object.values(seen).every((two) => two.length === 2) && new Set(Object.values(seen).map((two) => two[0])).size === 4, seen);
    await nav("Reminders"); await qa("chat/good"); await ask("explain my plan again"); check("on another page it links to the plan", (await links().allInnerTexts()).join() === "View Action Plan", await links().allInnerTexts());
    await ask("why is my risk high?"); facts = await context_(); check("the result is talked through with its factors, their values and what each one adds", facts.patient.raising_it_biggest_first.length > 2 && facts.patient.raising_it_biggest_first.some((item) => /BMI \d/.test(item.their_value)) && facts.patient.raising_it_biggest_first.some((item) => /would be about \d+% instead of/.test(item.if_changed)) && /in 100 people/.test(facts.patient.in_people), facts);
    check("no page errors", errors.length === 0, errors);
  } finally { await browser.close(); }
  console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})().catch((error) => { console.error("ABORTED", error.message.slice(0, 800)); process.exit(1); });
