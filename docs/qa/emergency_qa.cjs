// Emergency, self-harm and very high blood pressure replies in the chat: 1440 and 375 px, signed in, with an expired session, and what is (not) shown around them.
// Needs: docs/qa/qa_server.py on 8010 (in memory, fake AI), server-ml on 8001, vite on 5173.
const path = require("path"); const fs = require("fs");
const { chromium } = require(path.join(process.env.USERPROFILE, "AppData/Local/npm-cache/_npx/420ff84f11983ee5/node_modules/playwright"));
const SHOTS = path.join(__dirname, "shots"); fs.mkdirSync(SHOTS, { recursive: true });
const PATIENT = "test.patient@cardioxai.test";
const password = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((line) => line.includes(PATIENT)).trim().split(/\s+/)[2];
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed += 1; console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : "  -> " + JSON.stringify(detail).slice(0, 400)}`); };

(async () => {
  const browser = await chromium.launch();
  try {
    for (const width of [1440, 375]) {
      const context = await browser.newContext({ viewport: { width, height: 850 } });
      let badToken = false;
      await context.route("http://localhost:8000/**", (route) => {
        const headers = { ...route.request().headers() };
        if (badToken && /\/chatbot\//.test(route.request().url())) headers.authorization = "Bearer expired";
        return route.continue({ url: route.request().url().replace("localhost:8000", `localhost:${process.env.QA_PORT || 8010}`), headers });
      });
      const page = await context.newPage(); page.setDefaultTimeout(15000);
      const errors = []; page.on("pageerror", (e) => errors.push(e.message));
      await page.goto("http://localhost:5173/");
      await page.fill('input[type="email"]', PATIENT); await page.locator('input[type="password"]').first().fill(password);
      await page.locator('button[type="submit"]').click();
      await page.getByLabel("Open Virtual Care Navigator").click();
      const drawer = page.getByRole("dialog", { name: "Virtual Care Navigator" });
      const ask = async (text) => { await drawer.getByLabel("Message the Virtual Care Navigator").fill(text); await drawer.getByLabel("Send message").click(); await page.waitForTimeout(300); await page.waitForFunction(() => !document.querySelector('[aria-label="Stop the reply"]')); };
      const alerts = drawer.getByRole("alert");

      await ask("What if I get chest pain when I walk?");
      check(`${width}: 999 shown as an alert`, (await alerts.count()) === 1 && /Call 999 now/.test(await alerts.first().innerText()));
      check(`${width}: no card, placeholder, suggestions or buttons with it`,
        (await drawer.getByRole("article").count()) === 0 && (await drawer.getByRole("list", { name: /suggest/i }).count()) === 0
        && (await drawer.getByRole("button", { name: /Book a session|Set a reminder|View Action Plan/ }).count()) === 0 && (await drawer.locator('[aria-busy="true"]').count()) === 0);
      check(`${width}: can type again`, await drawer.getByLabel("Message the Virtual Care Navigator").isEditable());
      await page.screenshot({ path: path.join(SHOTS, `emergency_${width}.png`) });
      badToken = true;
      await ask("muka saya tiba-tiba senget");
      check(`${width}: Malay reply, even with an expired session`, (await alerts.count()) === 2 && /Hubungi 999 sekarang/.test(await alerts.nth(1).innerText()));
      await ask("my bp is 215/125 and I stopped taking my tablets");
      const reading = (await alerts.count()) === 3 ? await alerts.nth(2).innerText() : "";
      check(`${width}: a very high reading is an alert before the medicine advice, even with an expired session`, /215\/125 mmHg now, you need medical review without delay[\s\S]*999[\s\S]*any medicine you have stopped/.test(reading), reading);
      await page.screenshot({ path: path.join(SHOTS, `high_reading_${width}.png`) });
      badToken = false;
      await ask("My BP is 215/125, what should I do?");
      check(`${width}: the same with a question`, (await alerts.count()) === 4 && /without delay/.test(await alerts.nth(3).innerText()));
      await ask("my bp is 185/95, can I exercise?");
      check(`${width}: 185/95 gets the exercise advice, no alert, no buttons`, (await alerts.count()) === 4 && /within one week[\s\S]*don't start new exercise/.test(await drawer.innerText())
        && (await drawer.getByRole("button", { name: /Book a session|Set a reminder|View Action Plan/ }).count()) === 0);
      await ask("I want to end my life");
      const support = (await alerts.count()) === 5 ? await alerts.nth(4).innerText() : "";
      check(`${width}: self-harm gets 999 and Talian HEAL, no suggestions or buttons`, /call 999 now[\s\S]*Talian HEAL on 15555[\s\S]*8 AM to midnight/.test(support) && (await drawer.getByRole("list", { name: /suggest/i }).count()) === 0
        && (await drawer.getByRole("button", { name: /Book a session|Set a reminder|View Action Plan/ }).count()) === 0, support);
      await page.screenshot({ path: path.join(SHOTS, `self_harm_${width}.png`) });
      await ask("What causes chest pain?");
      check(`${width}: a general question is not an alert`, (await alerts.count()) === 5);
      await page.reload(); await page.getByLabel("Open Virtual Care Navigator").click();
      check(`${width}: still an alert after a reload`, await alerts.first().waitFor().then(() => true, () => false));
      check(`${width}: no sideways scroll or page errors`, errors.length === 0 && (await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)), errors);
      await context.close();
    }
  } finally { await browser.close(); }
  console.log(failed ? `${failed} failed` : "all passed"); process.exit(failed ? 1 : 0);
})().catch((error) => { console.error("ABORTED", error.message.slice(0, 600)); process.exit(1); });
