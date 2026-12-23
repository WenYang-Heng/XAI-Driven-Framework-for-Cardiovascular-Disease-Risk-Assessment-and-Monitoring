// Question routing in the chat: suggested questions, follow-ups about a what-if, two questions in one message, refusals.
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

    let before = await heard();
    let text = await ask("Good morning");
    check("a greeting is answered", /Hello! I can explain/.test(text), text);
    text = await ask("Who won the football last night?");
    let after = await heard();
    check("an unrelated question is refused with no request", refused.test(text) && after.replies === before.replies && after.embeddings === before.embeddings, [text, after]);

    await ask("What if I lose 1 kg?"); after = await heard();
    check("an unchanged score makes no request", after.replies === before.replies && after.embeddings === before.embeddings, after);
    await ask("What if I also quit smoking?");
    text = await press("How do I get there?"); after = await heard();
    check("'How do I get there?' is about the card's changes", /stopping smoking/.test(after.input.at(-1).content) && /healthy weight/.test(after.input.at(-1).content) && after.input.length === 3 && !refused.test(text), after.input.slice(1));
    await ask("What if I quit smoking and lose 1 kg?"); before = await heard();
    await drawer.getByRole("article", { name: "What-if result" }).last().getByRole("button", { name: "More" }).click();
    text = await press("Which change should I start with?"); after = await heard();
    check("'Which change should I start with?' is answered from the score", /start with quitting smoking/.test(text) && after.replies === before.replies, text);
    text = await ask("why?");
    check("'why?' explains what moved the score", /Quitting smoking lowers your estimate/.test(text) && /For weight, this score only changes/.test(text), text);
    await page.screenshot({ path: path.join(SHOTS, "routing_followups.png") });

    text = await ask("What if I quit smoking, and will I gain weight?"); after = await heard();
    check("two questions: one scenario, and the other question is passed on", /Quit smoking/.test(text) && !/Weight \d/.test(text) && /Also answer this: will I gain weight\?/.test(after.input.at(-1).content), [text, after.input.at(-1)]);
    await ask("How can I eat less salt?"); await ask("What is BMI?"); after = await heard();
    check("a new topic keeps the conversation, without the what-if's numbers", after.input.at(-1).content === "What is BMI?" && after.input.length > 3 && !/72\.2|percentage point|\d%/.test(JSON.stringify(after.input.slice(2))), after.input.slice(2));
    await ask("tell me more"); after = await heard();
    check("a follow-up is sent with the question it is about", after.input.at(-3).content === "What is BMI?", after.input.slice(2));

    // a change that is stated, not asked about
    before = await heard(); text = await ask("my bp is 128/82");
    check("a stated change is asked about, with no request", /Is this what you mean\?/.test(text) && /get your blood pressure to 128\/82/.test(text) && (await heard()).replies === before.replies, text);
    await page.screenshot({ path: path.join(SHOTS, "routing_offer.png") });
    text = await press("Yes, show me");
    check("the button scores it", /Blood pressure [^\n]*→ 128\/82/.test(text) && /With changes/.test(text), text);
    text = await ask("i stopped taking my bp tablets");
    check("stopping a medicine gets the fixed advice", /contact your doctor or pharmacist soon/.test(text), text);

    // the starter questions each page shows
    for (const name of ["Risk Explorer", "Action Plan", "Reminders", "Appointments"]) {
      await close(); await nav(new RegExp(`^${name}`)); await page.waitForTimeout(500); await open();
      await drawer.getByRole("button", { name: /new chat/i }).first().click();
      const confirm = drawer.getByRole("button", { name: /^(start new|yes|clear|start new chat)/i }); if (await confirm.count()) await confirm.first().click();
      const starters = drawer.getByRole("list", { name: "Suggested questions" }).getByRole("listitem");
      const questions = await starters.allInnerTexts();
      const bad = [];
      for (const question of questions) if (refused.test(await ask(question))) bad.push(question);
      check(`${name}: every starter question is answered (${questions.length})`, questions.length > 0 && bad.length === 0, [questions, bad]);
    }
    check("no page errors", errors.length === 0, errors);
  } finally { await browser.close(); }
  console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})().catch((error) => { console.error("ABORTED", error.message.slice(0, 700)); process.exit(1); });
