// The three ways into an empty chat: learn, my results, a what-if. Opening a list asks nothing.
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

(async () => {
  const browser = await chromium.launch();
  try {
    const context = await browser.newContext({ viewport: { width: WIDTH, height: WIDTH < 500 ? 667 : 900 } });
    await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
    const page = await context.newPage(); page.setDefaultTimeout(12000);
    const errors = []; page.on("pageerror", (e) => errors.push(e.message));
    const chats = []; page.on("request", (r) => { if (/api\/chatbot\//.test(r.url())) chats.push(JSON.parse(r.postData() || "{}").message); });
    await fetch(`http://${HOST}/qa/chat/good`);
    await page.goto("http://localhost:5173/");
    await page.fill('input[type="email"]', PATIENT); await page.locator('input[type="password"]').first().fill(password);
    let loaded = page.waitForResponse((r) => /patient-assessments\/history/.test(r.url()));
    await page.locator('button[type="submit"]').click(); await loaded; await page.waitForTimeout(500);
    const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" }), start = drawer.getByRole("region", { name: "Ways to start" });
    const learn = drawer.getByRole("region", { name: "Learn about CVD" }), results = drawer.getByRole("region", { name: "Understand my results" }), back = drawer.getByRole("button", { name: "Back to the three choices" });
    const box = drawer.getByLabel("Message the Virtual Care Navigator"), card = (name) => start.getByRole("button", { name });
    const open = async () => { await page.getByLabel("Open Virtual Care Navigator").click(); await drawer.waitFor(); };
    const settled = async () => { await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]')); };
    const fresh = async () => { await drawer.getByLabel("New chat").click(); await drawer.getByRole("button", { name: "Start new chat" }).click(); await start.waitFor(); };

    // No check-in yet
    await open(); await card(/Understand my results/).click(); let text = await results.innerText();
    check("no result yet: the list is about taking the assessment", /How do I take the risk assessment/.test(text) && !/\bmy (?:risk|latest)/.test(text), text);

    await (async () => { const r = await fetch(`http://${HOST}/api/patient-assessments`, { method: "POST", headers: await jsonHeaders(PATIENT, password), body: JSON.stringify(BASE) }); if (!r.ok) throw new Error(`assessment ${r.status}`); })();
    loaded = page.waitForResponse((r) => /patient-assessments\/history/.test(r.url())); await page.reload(); await loaded; await page.waitForTimeout(500); await open();
    const thread = drawer.locator("[data-steady-scroll]").first(), greeting = drawer.getByText("I'm your Virtual Care Navigator"), header = drawer.locator("header");
    const gap = await greeting.evaluate((el) => el.getBoundingClientRect().top - el.closest("[data-steady-scroll]").getBoundingClientRect().top);
    check("the welcome starts at the top, with no empty space above it", gap >= 0 && gap < 60 && (await thread.evaluate((el) => el.scrollTop)) === 0, gap);
    const notice = drawer.getByText(/General guidance only, not a diagnosis/), [n, h, d] = [await notice.locator("..").boundingBox(), await header.boundingBox(), await drawer.boundingBox()];
    check("the 999 notice is right under the header, the full width", /call 999 now/.test(await notice.innerText()) && Math.abs(n.y - h.y - h.height) <= 1 && Math.abs(n.width - d.width) <= 2, [n, h, d]);
    const prompts = drawer.getByRole("list", { name: "Suggested questions" }).getByRole("button");
    check("the page's questions are wrapped and readable in full", (await prompts.count()) >= 3 && (await drawer.getByText("Suggested for your Risk Explorer").count()) === 1 && await prompts.evaluateAll((items) => items.every((item) => item.scrollWidth <= item.clientWidth && item.getBoundingClientRect().right <= item.closest("[data-steady-scroll]").getBoundingClientRect().right)));
    check("the what-if button is outside the message box, and Send waits for text", !(await box.evaluate((el) => el.parentElement.textContent.includes("Try a what-if"))) && (await drawer.getByLabel("Send message").isDisabled()));
    if (WIDTH < 500) await drawer.getByRole("button", { name: /^Try a what-if How/ }).scrollIntoViewIfNeeded();
    const all = await Promise.all([/Learn about CVD/, /Understand my results/, /Try a what-if/].map((name) => card(name).boundingBox())), send = await box.boundingBox();
    check("three choices, all in view above the text box, big enough to press", all.every((b) => b && b.height >= 44 && b.y >= 0 && b.y + b.height <= send.y + 1), all);
    if (WIDTH < 500) await thread.evaluate((el) => { el.scrollTop = 0; });
    check("the greeting is in view and the hint fits on one line", (await drawer.getByText("I'm your Virtual Care Navigator").evaluate((el) => el.getBoundingClientRect().top)) >= (await drawer.locator("header").evaluate((el) => el.getBoundingClientRect().bottom)) && await box.evaluate((el) => el.scrollHeight <= el.clientHeight));
    check("the text box has the focus", await box.evaluate((el) => el === document.activeElement));
    await page.screenshot({ path: path.join(SHOTS, `start_${WIDTH}.png`) });

    await box.fill("my own question"); await card(/Learn about CVD/).click();
    check("the topics open in the same place, with the keyboard on Back", (await learn.getByRole("listitem").count()) === 7 && (await back.evaluate((el) => el === document.activeElement)));
    check("nothing is asked yet, and typed text stays", chats.length === 0 && (await box.inputValue()) === "my own question", chats);
    check("no sideways scrolling", await drawer.evaluate((el) => el.scrollWidth <= el.clientWidth));
    await page.screenshot({ path: path.join(SHOTS, `start_${WIDTH}_learn.png`) });
    await back.click(); check("Back returns to the choice it came from", await card(/Learn about CVD/).evaluate((el) => el === document.activeElement));
    await card(/Learn about CVD/).click(); await learn.getByRole("button", { name: "Cholesterol and your arteries" }).click(); await settled(); text = await drawer.innerText();
    check("a topic asks its question and is answered", chats.join() === "What does high cholesterol do to my arteries?" && /Stopping smoking helps/.test(text), [chats, text]);
    check("the greeting goes with them, and each message says who and when", (await greeting.count()) === 0 && (await drawer.getByText(/^You · \d+:\d\d [AP]M$/).count()) === 1 && (await drawer.getByText(/^Virtual Care Navigator · \d+:\d\d [AP]M$/).count()) === 1);
    check("the choices are gone once there is a conversation; the what-if button stays", (await start.count()) === 0 && (await learn.count()) === 0 && (await drawer.getByRole("button", { name: "Try a what-if" }).count()) === 1);

    await drawer.getByLabel("New chat").click(); check("the 999 notice stays while asking to clear the chat", await notice.isVisible()); await drawer.getByRole("button", { name: "Keep chatting" }).click();
    await fresh(); await card(/Understand my results/).click(); await results.getByRole("button", { name: "What is my latest risk?" }).click(); await settled(); text = await drawer.innerText();
    check("my results: the app answers from the saved check-in", /\d+%/.test(text.split("What is my latest risk?").pop()), text);
    await fresh(); const before = chats.length; await card(/Try a what-if/).click(); await drawer.getByRole("region", { name: "Lifestyle Simulator" }).getByText("Blood sugar").first().waitFor();
    check("a what-if opens the simulator at once, with no request", chats.length === before);
    await drawer.getByRole("button", { name: /^Back/ }).click(); await box.fill("What is cholesterol?"); await drawer.getByLabel("Send message").click(); await settled();
    check("typing works from the start as well", chats.at(-1) === "What is cholesterol?" && (await start.count()) === 0);

    // Sources: a citation that is not borne out is taken out, and a page for the public opens from its chip
    await fetch(`http://${HOST}/qa/chat/cites`); await box.fill("How does smoking damage my heart?"); await drawer.getByLabel("Send message").click(); await settled(); text = (await drawer.innerText()).split("How does smoking damage my heart?").pop();
    const chip = drawer.getByRole("link", { name: /US NHLBI Smoking and Your Heart/ });
    check("a source stays only where it says so", /plaque builds up \(US NHLBI Smoking and Your Heart\)/.test(text) && /It also stiffens them\./.test(text), text);
    check("its chip links to the page, in a new tab", (await chip.getAttribute("href")) === "https://www.nhlbi.nih.gov/health/heart/smoking" && (await chip.getAttribute("target")) === "_blank" && /noopener/.test(await chip.getAttribute("rel")));
    const inside = async (item) => { const a = await item.boundingBox(), b = await drawer.boundingBox(); return a.x >= b.x && a.x + a.width <= b.x + b.width; };
    check("the reply and its chip stay inside the chat", (await inside(chip)) && (await inside(drawer.getByText("Chemicals in smoke damage"))), await chip.boundingBox());
    await page.screenshot({ path: path.join(SHOTS, `start_${WIDTH}_source.png`) }); await fetch(`http://${HOST}/qa/chat/good`);

    // Another page, and a page that opens the chat with its own what-ifs
    await fresh(); await drawer.getByLabel("Close chatbot").click(); await page.locator("aside, nav").getByRole("button", { name: /^Reminders/ }).first().click(); await page.waitForTimeout(500); await open(); await card(/Understand my results/).click();
    check("a page that does not know the result still offers it", /Why is my risk at this level/.test(await results.innerText()), await results.innerText());
    check("no page errors", errors.length === 0, errors);
  } catch (error) { failed += 1; console.log("STOPPED", error.message.slice(0, 900)); } finally { await browser.close(); }
  console.log(failed ? `${failed} FAILED` : "ALL PASSED"); process.exit(failed ? 1 : 0);
})();
