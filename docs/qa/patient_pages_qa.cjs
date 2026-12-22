// The whole patient journey by clicking, at 1440 and 375 px: assessment form, result, plan, reminders, appointments, history, chat, log out.
// Needs: a FRESH docs/qa/qa_server.py on QA_PORT (in memory, fake AI, no email), server-ml on 8001, vite on 5173. Optional: WIDTH=1440 or 375.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const SHOTS = path.join(__dirname, "shots", "patient"); fs.mkdirSync(SHOTS, { recursive: true });
const HOST = `localhost:${process.env.QA_PORT || 8010}`, WIDTH = Number(process.env.WIDTH || 1440);
const passwords = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/);
const password = (email) => passwords.find((line) => line.includes(email)).trim().split(/\s+/)[2];
const PATIENT = "test.patient@cardioxai.test", DOCTOR = "test.clinician@cardioxai.test";
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${WIDTH}: ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 600)}`); };

async function signIn(browser, email, width) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, timezoneId: "Asia/Kuala_Lumpur" });
  await context.route("http://localhost:8000/**", (route) => route.continue({ url: route.request().url().replace("localhost:8000", HOST) }));
  const page = await context.newPage(); page.setDefaultTimeout(6000);
  const log = [];
  page.on("pageerror", (e) => log.push("pageerror " + e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|demo reminder email/.test(m.text())) log.push(m.text().slice(0, 250)); });
  page.on("response", (r) => { if (r.status() >= 400 && !/send-test-email/.test(r.url()) && !(r.status() === 404 && /\/api\/(profile|action-plans\/assessment)\//.test(r.url()))) log.push(`HTTP ${r.status()} ${r.request().method()} ${r.url().replace(/[?].*/, "")}`); });
  await page.goto("http://localhost:5173/");
  await page.fill('input[type="email"]', email); await page.locator('input[type="password"]').first().fill(password(email));
  await page.locator('button[type="submit"]').click();
  return { page, log };
}

(async () => {
  const browser = await chromium.launch();
  try {
    const doctor = await signIn(browser, DOCTOR, 1440);
    await doctor.page.getByRole("link", { name: /schedule/i }).first().waitFor(); await doctor.page.goto("http://localhost:5173/schedule"); await doctor.page.waitForTimeout(1500); // creates the doctor's profile and hours
    const { page: p, log } = await signIn(browser, PATIENT, WIDTH);
    const shot = (name) => p.screenshot({ path: path.join(SHOTS, `${name}_${WIDTH}.png`), fullPage: true });
    const fits = async (name) => { await p.waitForTimeout(500); const wide = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth); check(`${name}: no sideways scroll`, wide <= 0, wide); await shot(name); };
    const nav = async (name) => { await p.getByRole("button", { name, exact: true }).locator("visible=true").first().click(); await p.waitForTimeout(400); };
    const button = (name) => p.getByRole("button", { name }).locator("visible=true").first();
    const step = async (name, run) => { try { await run(); } catch (error) { check(name, false, error.message.split("\n").slice(0, 4).join(" ")); await shot(`failed_${name.replace(/\W+/g, "_")}`); await p.reload(); await p.waitForTimeout(1200); } };
    const body = () => p.locator("body").innerText();

    // ---- a new patient, and the form
    await button(/^Risk Explorer$/).waitFor(); await p.waitForTimeout(800); await fits("risk_empty");
    for (const [name, words] of [["Action Plan", /assessment/i], ["Reminders", /No |yet|reminder/i], ["Appointments", /doctor/i]]) await step(`${name} with no data`, async () => { await nav(name); await p.waitForTimeout(700); check(`${name} with no data has something to say`, words.test(await body())); await fits(`${name.replace(" ", "_")}_empty`); });
    await nav("Risk Explorer");
    await step("form", async () => {
      await button(/assessment/i).click(); await p.getByLabel(/^Age/).waitFor(); await fits("form_1");
      const age = p.getByLabel(/^Age/);
      check("a first form has no made-up numbers", (await age.inputValue()) === "" && (await p.getByLabel(/^Weight/).inputValue()) === "");
      await button("Continue").click(); check("an empty form asks for the numbers", (await p.getByText("Enter your age.").count()) === 1 && (await p.getByText("Enter your weight.").count()) === 1); await shot("form_problems");
      await p.getByLabel(/^Height/).fill("170"); await p.getByLabel(/^Weight/).fill("88");
      await age.fill(""); const empty = await age.inputValue(); await age.pressSequentially("58");
      check("a number box can be cleared and typed again", empty === "" && (await age.inputValue()) === "58", [empty, await age.inputValue()]);
      await age.fill("5"); await button("Continue").click(); await p.waitForTimeout(300);
      check("an impossible age (5) is stopped on its own step, with a reason", (await age.isVisible().catch(() => false)) && /18/.test(await body()), (await body()).slice(-500));
      if (!(await age.isVisible().catch(() => false))) await button("Back").click();
      await age.fill("58"); await p.getByRole("button", { name: "Male", exact: true }).click();
      await p.getByLabel(/^Height/).fill("170"); await p.getByLabel(/^Weight/).fill("88"); await button("Continue").click();
      const top = p.getByLabel(/^Systolic/), bottom = p.getByLabel(/^Diastolic/);
      await top.fill("90"); await bottom.fill("120"); await button("Continue").click(); await p.waitForTimeout(300);
      check("a bottom number above the top one is stopped, with a reason", await top.isVisible().catch(() => false), (await body()).slice(-400));
      if (!(await top.isVisible().catch(() => false))) await button("Back").click();
      await top.fill("152"); await bottom.fill("94");
      const group = (name) => p.getByRole("group", { name });
      await group(/told you that you have high blood/).getByRole("button", { name: "Yes" }).click();
      await group(/cholesterol level/).getByRole("button", { name: /^Well above/ }).click(); await group(/glucose level/).getByRole("button", { name: /^Normal/ }).click();
      await fits("form_2"); await button("Continue").click();
      await group(/currently smoke/).getByRole("button", { name: "Yes" }).click(); await group(/cigarettes a day/).getByRole("button", { name: "10 or more" }).click(); await group(/physical activity/).getByRole("button", { name: "No" }).click();
      await fits("form_3"); await button("Continue").click();
      const review = await body();
      check("the review shows what was entered", ["58 years", "170 cm", "88 kg", "152/94 mmHg", "10 or more a day"].every((text) => review.includes(text)), review.slice(0, 1500)); await fits("form_4");
      await button("Assess").click(); await p.getByRole("img", { name: /Your estimate sits/ }).waitFor();
    });
    let percent = "";
    await step("result", async () => {
      await p.waitForTimeout(1200); const text = await body(); percent = (text.match(/(\d+)%/) || [])[1];
      check("the result shows a percentage, group and main factors", !!percent && /(High|Moderate|Low)/.test(text) && /smok/i.test(text), text.slice(0, 1500));
      check("the result says it is not a diagnosis", /not a (medical )?diagnosis|does not (diagnose|replace)/i.test(text)); await fits("risk_result");
      if (await button(/View all|See all|All factors/i).isVisible().catch(() => false)) { await button(/View all|See all|All factors/i).click(); await fits("risk_factors_dialog"); await button("Close top factors").click(); }
      await p.reload(); await p.getByRole("img", { name: /Your estimate sits/ }).waitFor();
      check("the same result after a reload", (await body()).includes(`${percent}%`));
    });

    // ---- action plan
    let title = "";
    await step("plan", async () => {
      await nav("Action Plan"); await button("Create plan").waitFor(); await fits("plan_none"); await p.waitForTimeout(600); await button("Create plan").click();
      const dialog = p.getByRole("dialog"); const pick = async (text) => { const option = dialog.locator('[role="radio"], [role="checkbox"], button').filter({ hasText: text }).first(); if ((await option.getAttribute("aria-checked")) !== "true") await option.click(); }; const next = () => dialog.getByRole("button", { name: "Continue" }).click();
      await p.waitForTimeout(400); await shot("plan_questions_1");
      await pick("15–20 minutes"); await next(); await pick("Busy schedule"); await next(); await pick("Somewhat ready"); await next(); await pick("No preference"); await next();
      const groups = dialog.getByRole("radiogroup"); for (let i = 0; i < await groups.count(); i += 1) { const no = groups.nth(i).getByRole("radio", { name: "No" }); if ((await no.getAttribute("aria-checked")) !== "true") await no.click(); }
      await p.waitForTimeout(300); await shot("plan_questions_5");
      const box = await dialog.boundingBox(); check("the plan questions fit on the screen", box.x >= 0 && box.x + box.width <= WIDTH, box);
      await next(); await shot("plan_questions_6"); await dialog.getByRole("button", { name: /Create (new )?plan/ }).click();
      await p.locator("article").first().waitFor({ timeout: 40000 }); await p.waitForTimeout(700); await fits("plan");
      check("the plan has at least 3 actions", (await p.locator("article").count()) >= 3, await p.locator("article").count());
      const first = p.locator("article").first(); title = (await first.getByRole("heading").first().innerText()).trim();
      await first.getByRole("button", { name: /done|complete|start|log/i }).first().click(); await p.waitForTimeout(900); await shot("plan_marked");
      const marked = await p.locator("article").first().innerText(); await p.reload(); await nav("Action Plan"); await p.locator("article").first().waitFor(); await p.waitForTimeout(500);
      check("marking an action is kept after a reload", (await p.locator("article").first().innerText()).split("\n").slice(0, 8).join() === marked.split("\n").slice(0, 8).join(), [marked, await p.locator("article").first().innerText()]);
      const remind = p.locator("article").getByRole("button", { name: "Remind me", exact: true });
      if (await remind.count()) { await remind.first().click(); await p.waitForTimeout(300); await shot("plan_reminder_form"); await p.locator("article").getByRole("button", { name: "Save", exact: true }).click(); await p.getByRole("button", { name: /Remove reminder for/ }).first().waitFor({ timeout: 8000 }).catch(() => {}); check("a reminder can be set from an action", /remind/i.test(await body()) && (await p.getByRole("button", { name: /Remove reminder for/ }).count()) === 1, (await body()).slice(0, 900)); }
    });

    // ---- reminders
    await step("reminders", async () => {
      await nav("Reminders"); await p.waitForTimeout(700); await button(/(New|Add|Create|Set).*reminder/i).click();
      const form = p.getByRole("heading", { name: "Create a health reminder" }).locator("../.."); await form.waitFor();
      await form.getByRole("button", { name: "Create reminder" }).click(); await p.waitForTimeout(300);
      check("an empty title is stopped with a reason", (await form.isVisible()) && /title/i.test(await form.innerText()) && /(enter|add|need|required|give)/i.test(await form.innerText()), await form.innerText());
      await form.getByLabel("Reminder title").fill("Evening walk"); const tomorrow = new Date(Date.now() + 86400000 + 8 * 3600000).toISOString().slice(0, 10);
      await form.getByLabel("Date").fill(tomorrow); await form.getByLabel("Time").fill("18:30"); await form.locator("select").first().selectOption("daily"); await shot("reminder_form");
      await form.getByRole("button", { name: "Create reminder" }).click(); await p.getByRole("heading", { name: "Evening walk" }).waitFor(); await fits("reminders");
      check("the reminder shows its time and repeat", /6:30\s?PM|18:30/i.test(await body()) && /(Every day|Daily)/i.test(await body()), (await body()).slice(0, 1200));
      await button("Edit Evening walk").click(); const edit = p.getByRole("heading", { name: "Edit health reminder" }).locator("../.."); await edit.getByLabel("Reminder title").fill("Morning walk"); await edit.getByLabel("Time").fill("07:15"); await edit.getByRole("button", { name: "Save reminder" }).click();
      await p.getByRole("heading", { name: "Morning walk" }).waitFor(); check("editing changes the title and time", /7:15|07:15/.test(await body()));
      await p.waitForTimeout(5500); // the demo email is sent 5 seconds after a new reminder
      await button("Delete Morning walk").click(); await p.waitForTimeout(500); if (await button(/^(Delete|Delete reminder|Yes.*)$/).isVisible().catch(() => false)) await button(/^(Delete|Delete reminder|Yes.*)$/).click();
      await p.getByRole("heading", { name: "Morning walk" }).waitFor({ state: "detached", timeout: 8000 }).catch(() => {}); check("deleting removes it", (await p.getByRole("heading", { name: "Morning walk" }).count()) === 0);
    });

    // ---- appointments
    await step("appointments", async () => {
      await nav("Appointments"); await button(/Book/).waitFor(); await fits("appointments"); await button(/^Book/).click(); await p.waitForTimeout(1200);
      const chooseTime = async (nth) => { const day = p.locator('button[data-date]:not([aria-disabled="true"])').locator("visible=true"); await day.first().waitFor(); await day.nth(Math.min(nth, (await day.count()) - 1)).click(); await p.waitForTimeout(500);
        const slot = p.getByRole("group", { name: /times$/ }).getByRole("button").first(); await slot.click(); await fits(`booking_time_${nth}`); await button("Continue").click(); };
      await chooseTime(3); await button("Confirm booking").waitFor(); await fits("booking_confirm"); await button("Confirm booking").click(); await button("Done").waitFor(); await fits("booking_done"); await button("Done").click();
      await button("Reschedule").waitFor(); check("the booking is listed", true); await fits("appointments_booked");
      await button("Reschedule").click(); await p.waitForTimeout(1200); await chooseTime(5); await button("Confirm new time").click(); await button("Done").click(); await button("Reschedule").waitFor(); check("it can be moved", true);
      await nav("Reminders"); await p.waitForTimeout(700); check("its reminder is on the Reminders page", /Session/.test(await body()), (await body()).slice(0, 900)); await shot("reminders_with_session");
      await nav("Appointments"); await button(/^Cancel/).click(); const dialog = p.getByRole("dialog"); await dialog.waitFor(); await shot("cancel_dialog"); await dialog.getByRole("button", { name: "Cancel appointment" }).click();
      await p.getByText("Your appointment was cancelled.").first().waitFor(); await p.waitForTimeout(500); check("it can be cancelled", await p.getByText("No upcoming appointments").first().waitFor().then(() => true, () => false)); await fits("appointments_after");
    });

    // ---- a second check-in, history
    await step("history", async () => {
      await nav("Risk Explorer"); await p.waitForTimeout(500); await button(/(Retake|Redo|New|Update|Take|Start).*(assessment|check-?in)/i).click(); await p.waitForTimeout(500);
      if (!(await p.getByLabel(/^Age/).isVisible().catch(() => false))) await button(/start|new|assessment/i).click();
      await p.getByLabel(/^Age/).waitFor(); check("a retake starts from the last answers", (await p.getByLabel(/^Age/).inputValue()) === "58" && (await p.getByRole("button", { name: "Male", exact: true }).getAttribute("aria-pressed")) === "true");
       await p.getByLabel(/^Weight/).fill("80"); await button("Continue").click(); check("a retake keeps the diagnosis", (await p.getByRole("group", { name: /told you that you have high blood/ }).getByRole("button", { name: "Yes" }).getAttribute("aria-pressed")) === "true"); await p.getByLabel(/^Systolic/).fill("138"); await p.getByRole("group", { name: /cholesterol level/ }).getByRole("button", { name: /^Not sure/ }).click(); await p.getByRole("group", { name: /glucose level/ }).getByRole("button", { name: /^Not sure/ }).click(); await button("Continue").click(); await p.getByRole("group", { name: /currently smoke/ }).getByRole("button", { name: "No" }).click(); await button("Continue").click(); await button("Assess").click();
      await p.getByRole("img", { name: /Your estimate sits/ }).waitFor(); await p.waitForTimeout(900); const now = ((await body()).match(/(\d+)%/) || [])[1];
      check("the estimate is not higher after quitting smoking", Number(now) <= Number(percent), [percent, now]); await fits("risk_result_2");
      await p.getByRole("button", { name: /^View check-in/ }).first().waitFor(); await p.waitForTimeout(900); await fits("history");
      check("both check-ins are listed", (await p.getByRole("button", { name: /^View check-in/ }).count()) === 2);
      await p.getByRole("button", { name: /^View check-in/ }).nth(1).click(); await p.waitForTimeout(500); check("an old check-in opens read-only", (await p.getByLabel(/^Weight/).isDisabled()) && (await p.getByLabel(/^Weight/).inputValue()) === "88");
      for (let i = 0; i < 3; i += 1) await button("Continue").click(); await p.waitForTimeout(300); const old = await body(); await fits("history_view");
      check("it shows the answers that were given", ["152/94 mmHg", "10 or more a day"].every((text) => old.includes(text)) && /Physical activity\s*No/i.test(old) && /Total cholesterol\s*Well above normal/i.test(old), old.slice(0, 1200));
      await nav("Risk Explorer"); await p.waitForTimeout(400); await p.getByRole("button", { name: /^View check-in/ }).nth(0).click(); for (let i = 0; i < 3; i += 1) await button("Continue").click(); await p.waitForTimeout(300);
      check("answers given as Not sure stay Not sure", /Total cholesterol\s*Not sure/i.test(await body()) && /Blood glucose\s*Not sure/i.test(await body()), (await body()).slice(0, 1200));
      await nav("Risk Explorer"); await p.waitForTimeout(400); await p.getByRole("button", { name: /^Delete check-in/ }).nth(1).click(); await p.getByRole("button", { name: "Delete", exact: true }).click(); 
      check("a check-in can be deleted", await p.getByRole("button", { name: /^View check-in/ }).nth(1).waitFor({ state: "detached" }).then(() => p.getByRole("button", { name: /^View check-in/ }).count()).then((left) => left === 1, () => false));
    });

    // ---- chat, log out
    await step("chat", async () => {
      await button("Open Virtual Care Navigator").click(); const drawer = p.getByRole("dialog", { name: "Virtual Care Navigator" }); await drawer.getByLabel("Message the Virtual Care Navigator").fill("What is my latest risk?"); await drawer.getByLabel("Send message").click();
      await drawer.getByText(/Your latest check-in/).first().waitFor(); check("the chat answers from the saved result", true); await shot("chat"); await drawer.getByLabel("Close chatbot").click();
    });
    await step("log out", async () => { await button("Log out").click(); await p.locator('input[type="email"]').waitFor(); check("log out returns to sign-in", true); });
    check("no page errors or failed requests", log.length === 0, [...new Set(log)]);
  } finally { await browser.close(); }
  console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})().catch((error) => { console.error("ABORTED", error.message.slice(0, 800)); process.exit(1); });
