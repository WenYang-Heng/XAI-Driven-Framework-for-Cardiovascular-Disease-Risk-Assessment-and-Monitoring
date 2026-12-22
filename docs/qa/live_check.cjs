// The 12 questions of the live checks (education, change of subject, after a what-if), against live_server.py. COSTS MONEY: see there.
// Prints each answer with its sources, next questions and timing; everything sent and received goes to shots/live.json (not committed).
const fs = require("fs"), path = require("path"); 
const { jsonHeaders } = require("./session.cjs"); const H = "http://localhost:8040", P = "test.patient@cardioxai.test";
const pw = fs.readFileSync(path.join(process.env.USERPROFILE, "Documents/CardioXAI-test-accounts.txt"), "utf8").split(/\r?\n/).find((l) => l.includes(P)).trim().split(/\s+/)[2];
const BASE = { user_id: "795826f1-d45f-4459-bc04-367b176fbd01", age: 62, sex: "male", height_cm: 170, weight: 82, bp_input_type: "exact", systolic_bp: 150, diastolic_bp: 92, cholesterol_input_type: "exact", total_cholesterol: 240, glucose_category: "normal", diabetes_history: "no", smoking_status: "yes", cigarettes_per_day: "10_or_more", diagnosed_hypertension: "yes", activity_level: "low", alcohol_intake: "no" };
const TESTS = { A: ["What does high cholesterol do to my arteries?", "Tell me more", "I still don't get it", "Is mine high?", "Is my LDL high?"],
  B: ["How does high blood pressure damage my heart?", "What about smoking?", "Why does that happen?", "How does diabetes affect my blood vessels?"],
  C: ["CARD", "Why?", "How do I get there?", "What does smoking actually do to my heart?"] };
(async () => {
  const headers = await jsonHeaders(P, pw), out = [];
  const post = (r, b) => fetch(`${H}/api/${r}`, { method: "POST", headers, body: JSON.stringify(b) });
  const saved = await post("patient-assessments", BASE); if (!saved.ok) throw new Error(`save ${saved.status}`);
  const state = async () => (await fetch(`${H}/live/state`)).json();
  for (const [name, questions] of Object.entries(TESTS)) {
    let messages = [], levers = null;
    for (const q of questions) {
      if (q === "CARD") { levers = { smoking: { action: "quit" }, weight: { kg: 80 } }; messages.push({ role: "assistant", content: "Here is the what-if you tried (smoking: non-smoker; body weight: 80 kg).", what_if_card: true }); continue; }
      const before = await state(), t0 = Date.now(); let first = null, buf = "", final = null;
      const r = await post("chatbot/stream", { message: q, conversation_history: messages.slice(-6), what_if_levers: levers, from_chip: false, page_context: { page: "assessment_result", assessment_status: "current", confidence_level: "high" } });
      const dec = new TextDecoder(); for await (const c of r.body) { buf += dec.decode(c, { stream: true }); if (first === null && buf.includes("event: ")) first = Date.now() - t0; }
      const ms = Date.now() - t0; for (const b of buf.split("\n\n")) if (b.startsWith("event: done")) final = JSON.parse(b.split("data: ")[1]);
      const after = await state(), ai = after.calls > before.calls;
      messages.push({ role: "user", content: q }, { role: "assistant", content: final.reply.slice(0, 500), what_if_card: !!final.what_if }); if (final.what_if) levers = final.what_if.levers;
      out.push({ test: name, q, reply: final.reply, suggestions: final.suggested_questions, sources: final.sources, urgent: final.urgent, first, ms, ai, embeddings: after.embeddings - before.embeddings, rm: after.rm - before.rm, last: ai ? after.last : null });
      console.log(`\n[${name}] ${q}  (${ai ? "AI" : "app"}, first ${first} ms, all ${ms} ms${ai ? ", tokens " + after.last.usage : ""})\n${final.reply}\n  sources: ${final.sources.map((s) => s.name + " / " + s.section).join("; ") || "-"}\n  next: ${final.suggested_questions.join(" | ")}`);
    }
  }
  const end = await state(); console.log(`\nTOTAL calls ${end.calls}, embeddings ${end.embeddings}, RM ${end.rm.toFixed(4)}`); fs.writeFileSync(path.join(__dirname, "shots", "live.json"), JSON.stringify(out, null, 1));
})().catch((e) => { console.log("STOPPED", e.message); process.exit(1); });
