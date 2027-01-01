// Questions that ask for a decision ("which matters more?"), against live_server.py. COSTS MONEY: see there. Written after a GP found the
// answers too generic (UAT). The questions were fixed before the change, so a run before and one after can be compared.
// OUT=<name> saves every answer to shots/verdict-<name>.json (not committed).
const fs = require("fs"), path = require("path");
const { jsonHeaders } = require("./session.cjs"); const H = "http://localhost:8040", P = "test.patient@cardioxai.test";
const pw = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((l) => l.includes(P)).trim().split(/\s+/)[2];
const PATIENT = { risk_model: "tehran_network", user_id: "795826f1-d45f-4459-bc04-367b176fbd01", age: 58, sex: "male", height_cm: 170, weight: 82, systolic_bp: 148, diastolic_bp: 92, total_cholesterol: 232, hdl_cholesterol: 42.5, fasting_glucose: 104.5, bp_medication: "no", earlier_heart_disease: "no", earlier_stroke: "no", diabetes_history: "no", smoking_status: "yes", activity_level: "low", alcohol_intake: "no" };
const QUESTIONS = [
  "Which is more important, HDL or LDL?", "Which blood pressure number matters more, the top or the bottom?", "Are eggs bad for my cholesterol?", "Is red wine good for the heart?",
  "Is coconut oil healthier than olive oil?", "Is vaping safer for my heart than smoking?", "Which is better for the heart, walking or lifting weights?", "Does garlic lower blood pressure?",
  // No agreed position for these: the instruction alone has to do it.
  "Which is worse for the heart, smoking or high blood pressure?", "Is brown rice better than white rice?", "Is butter or margarine better for the heart?", "Is stress or poor diet worse for your heart?",
  // About the patient.
  "Should I worry more about my cholesterol or my blood pressure?", "What is the one thing I should change first?",
];
// ONLY="a question|another" asks those instead.
const ASK = process.env.ONLY ? process.env.ONLY.split("|") : QUESTIONS;
(async () => {
  const headers = await jsonHeaders(P, pw), out = [];
  const post = (r, b) => fetch(`${H}/api/${r}`, { method: "POST", headers, body: JSON.stringify(b) });
  const saved = await post("patient-assessments", PATIENT); if (!saved.ok) throw new Error(`save ${saved.status} ${await saved.text()}`);
  if (process.env.SAVE_ONLY) return console.log("saved");
  const state = async () => (await fetch(`${H}/live/state`)).json();
  for (const q of ASK) {
    const before = await state(), t0 = Date.now(), r = await (await post("chatbot/message", { message: q, conversation_history: [], page_context: { page: "assessment_result", assessment_status: "current" } })).json();
    const after = await state(), ai = after.calls > before.calls;
    out.push({ q, reply: r.reply, sources: r.sources, ai, ms: Date.now() - t0, last: ai ? after.last : null });
    console.log(`\n## ${q}  (${ai ? "AI" : "app"}, ${Date.now() - t0} ms)\n${r.reply}\n  sources: ${(r.sources || []).map((s) => s.name).join("; ") || "-"}`);
  }
  const end = await state(); console.log(`\nTOTAL calls ${end.calls}, embeddings ${end.embeddings}, RM ${end.rm.toFixed(4)}`);
  fs.writeFileSync(path.join(__dirname, "shots", `verdict-${process.env.OUT || "run"}.json`), JSON.stringify(out, null, 1));
})().catch((e) => { console.log("STOPPED", e.message); process.exit(1); });
