// Who owns the numbers: refused AI text, "no change" reasons, and none / past / unavailable results in the chat.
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
    const sent = [];
    await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
    const page = await context.newPage(); page.setDefaultTimeout(15000);
    const errors = []; page.on("pageerror", (e) => errors.push(e.message));
    page.on("request", (r) => { if (/\/chatbot\//.test(r.url())) sent.push(JSON.parse(r.postData() || "{}").page_context); });
    await page.goto("http://localhost:5173/");
    await page.fill('input[type="email"]', PATIENT); await page.locator('input[type="password"]').first().fill(password);
    await page.locator('button[type="submit"]').click();
    const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" });
    const open = async () => { if (!(await drawer.isVisible())) await page.getByLabel("Open Virtual Care Navigator").click(); await drawer.waitFor(); };
    const ask = async (text) => {
      await open(); await drawer.getByLabel("Message the Virtual Care Navigator").fill(text); await drawer.getByLabel("Send message").click();
      await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]'));
      return (await drawer.innerText()).split(text).pop();
    };
    // Ready once the saved check-ins have answered (or failed): until then the chat only knows "loading".
    const ready = () => page.waitForResponse((r) => /patient-assessments\/history/.test(r.url())).then(() => page.waitForTimeout(500));
    const reload = async () => { const loaded = ready(); await page.reload(); await page.getByLabel("Open Virtual Care Navigator").waitFor(); await loaded; };
    const nav = (name) => page.locator("aside, nav").getByRole("button", { name }).first().click();
    const cards = drawer.getByRole("article", { name: "What-if result" });
    await page.getByLabel("Open Virtual Care Navigator").waitFor(); await reload();

    // no check-in yet
    await open();
    const starters = await drawer.innerText();
    check("no result: no score in the starter questions", !/\d+(\.\d+)?%/.test(starters), starters);
    const none = await ask("What does my risk score mean?");
    check("no result: says so, with no number", /take the risk assessment/.test(none) && !/\d+%/.test(none) && sent.at(-1).assessment_status === "none" && !("risk_score" in sent.at(-1)), [none, sent.at(-1)]);

    // an old check-in, then a new one
    const oldRisk = await save({ weight: 65, total_cholesterol: 180 }); await page.waitForTimeout(1100); const newRisk = await save({});
    await reload();
    await qa("chat/numbers");
    let text = await ask("What if I quit smoking?");
    check("AI text with invented numbers is replaced", !/3%, which|60%/.test(text) && /With changes/.test(text) && /quit date/.test(text), text);
    await qa("chat/reversed"); text = await ask("What if I quit smoking?");
    check("AI text that reverses the result is replaced", !/be careful/.test(text) && /percentage points lower/.test(text), text);
    await qa("chat/good"); text = await ask("What if I quit smoking?");
    check("a good explanation is shown under the app's numbers", /With changes[\s\S]*blood vessels/.test(text) && /check-in \d+ \w+ \d{4}/.test(text) && text.split("10-year chance").length === 2, text);

    // one what-if after another: the AI hears about the new scenario only, or every change when they are combined
    const heard = async () => (await (await qa("last-chat")).json()).input.slice(1).map((item) => item.content);
    const tried = (content) => (/- Changes to advise on: [^\n]*/.exec(JSON.parse(content).what_if) || [""])[0];
    await ask("What if I lose 12 kg?"); let input = await heard();
    check("a new what-if is sent without the last one", input.length === 2 && /Body weight/.test(tried(input[0])) && !/Smoking/.test(tried(input[0])), input);
    text = await ask("What if I also quit smoking?"); input = await heard();
    check("the app says that both changes move the score", /Quitting smoking and changing your weight each lower your estimate/.test(text), text);
    check("a combined what-if is sent with both changes", input.length === 2 && /Body weight/.test(tried(input[0])) && /Smoking/.test(tried(input[0])), input);
    await ask("What if I lose 1 kg?"); text = await ask("What if I also quit smoking?");
    check("the app credits smoking, not the 1 kg", /Quitting smoking accounts for the reduction in this estimate\. Changing your weight doesn't change the displayed score/.test(text), text);
    await cards.last().getByRole("button", { name: "Why this changed" }).click(); text = await cards.last().innerText();
    check("why the 1 kg does not count is one tap away, once", text.split("For weight, this score only changes").length === 2 && text.split("Quitting smoking lowers your estimate.").length === 2, text);
    await page.screenshot({ path: path.join(SHOTS, "numbers_combined.png") });
    await qa("chat/down");
    text = await ask("What if I lose 2 kg?");
    check("no change is explained once", text.split("For weight, this score only changes when your BMI goes below 25").length === 2 && /No change on this score/i.test(text), text);
    await page.screenshot({ path: path.join(SHOTS, "numbers_no_change.png") });

    // fine-tune still works on the new card
    await cards.last().getByRole("button", { name: /Fine-tune/ }).click();
    check("fine-tune opens on the card", await cards.last().getByRole("button", { name: /Quit/ }).first().waitFor().then(() => true, () => false));

    // past check-in, then back to the newest
    await page.keyboard.press("Escape").catch(() => {}); if (await drawer.isVisible()) await drawer.getByLabel("Close chatbot").click();
    await nav(/^Risk Explorer/);
    await page.getByRole("button", { name: /^View check-in from/ }).last().click();
    for (let step = 0; step < 3; step += 1) await page.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Back to records" }).click();
    await page.waitForTimeout(500);
    text = await ask("What does my risk score mean?");
    check("an old check-in is called past", sent.at(-1).assessment_status === "past" && new RegExp(`past check-in you have open, from [^,]+, gave ${Math.floor(oldRisk * 100 + 0.5)}%`).test(text) && text.includes(`${Math.floor(newRisk * 100 + 0.5)}%`), [sent.at(-1), text]);
    const pastDate = sent.at(-1).assessment_date;
    await drawer.getByLabel("Close chatbot").click(); await nav(/^Action Plan/); await page.waitForTimeout(400);
    await ask("How do I create an action plan?");
    check("other pages go back to the newest check-in", sent.at(-1).assessment_status === "current" && sent.at(-1).assessment_date > pastDate, [sent.at(-1), pastDate]);

    // database outage
    await qa("storage/down"); await reload();
    await nav(/^Risk Explorer/);
    check("outage: the page does not say there is no assessment", await page.getByText("Your saved results couldn't be loaded").waitFor().then(() => true, () => false));
    text = await ask("What if I quit smoking?");
    check("outage: the chat says it can't load the results", /can't load your saved results/.test(text) && !/\d+%/.test(text), text);
    await qa("storage/up"); await drawer.getByLabel("Close chatbot").click();
    await page.getByRole("button", { name: "Try again" }).first().click();
    check("outage over: try again brings the result back", await page.getByText(/in 100/).first().waitFor().then(() => true, () => false));
    check("no page errors", errors.length === 0, errors);
  } finally { await browser.close(); }
  console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})().catch((error) => { console.error("ABORTED", error.message.slice(0, 700)); process.exit(1); });
