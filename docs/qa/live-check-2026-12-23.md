# Live check of the chat, 2026-12-23

Real AI (`gpt-6-luna`), commit `b4bb339`, made-up patient (total cholesterol 240 mg/dL, 150/92 mmHg, smoker), in-memory server, `/api/chatbot/stream`. The 12 questions proposed in the 14b review: 9 AI requests, 9 embedding requests, RM 0.016 of the approved RM 0.10. Not a clinical review and not an evaluation: one run, read by the developer's assistant.

## A. Education

**What does high cholesterol do to my arteries?** (AI, first text 8.4 s, complete 8.4 s)

> High cholesterol can contribute to fatty deposits building up inside your artery walls. Over time, these deposits—called **plaque**—can make the arteries narrower and less flexible, like a pipe slowly narrowing; cholesterol carried in LDL (“bad”) particles plays a well-established role in this process (Malaysian Dyslipidaemia CPG 2023).
>
> If plaque narrows an artery or a blood clot blocks it, less blood can reach the heart or brain. This can lead to a heart attack or stroke; the gradual artery build-up is called **atherosclerosis**.

Sources: Malaysian Dyslipidaemia CPG 2023 · Low Density Lipoprotein Cholesterol (LDL-C). Next questions: What is plaque made of? · How can an artery blockage cause a stroke? · What can people do to protect their arteries?

**Tell me more** (AI, first text 4.1 s, complete 4.1 s)

> Over time, plaque can become unstable and crack. The body may form a blood clot over the damaged area; if the clot blocks blood flow to the heart or brain, it can cause a heart attack or stroke (Malaysian Dyslipidaemia CPG 2023).

Sources: Malaysian Dyslipidaemia CPG 2023 · Low Density Lipoprotein Cholesterol (LDL-C). Next questions: What happens when an artery gets blocked? · How does smoking affect artery walls? · What can people do to protect their arteries?

**I still don't get it** (AI, first text 5.2 s, complete 5.2 s)

> Think of your arteries like roads. Fatty buildup can make the road narrower, so blood has less room to flow; if the way gets blocked, the heart or brain may not get the blood it needs.

Sources: none. Next questions: How can people lower cholesterol? · What is the difference between total cholesterol and LDL? · Is my cholesterol raising my risk?

**Is mine high?** (answered by the app, 0.4 s)

> Your total cholesterol was 240 mg/dL in your check-in on 23 Dec 2026. That is well above normal (240 mg/dL or more). It counts all the cholesterol in your blood together, so it does not show whether your LDL ("bad") cholesterol is high. This is the value saved then, not a new reading.

Sources: none. Next questions: What is the difference between total cholesterol and LDL? · Is my cholesterol raising my risk? · What if my cholesterol was normal?

**Is my LDL high?** (answered by the app, 0.4 s)

> I don't have that number: the check-in does not ask for LDL, HDL or triglycerides. It has your total cholesterol: 240 mg/dL on 23 Dec 2026. That is not the same thing, and it can't tell you your LDL or HDL. A blood test called a lipid profile measures each of them, and a clinic can go through it with you.

Sources: none. Next questions: What is the difference between total cholesterol and LDL? · Is my cholesterol raising my risk? · What if my cholesterol was normal?

## B. Change of subject

**How does high blood pressure damage my heart?** (AI, first text 6.1 s, complete 6.1 s)

> High blood pressure makes your heart pump against greater force. Over time, this strains the heart muscle and can make it thicker and stiffer, so it may not pump as well.
>
> The extra pressure also puts strain on artery walls. This can contribute to fatty deposits narrowing the arteries; if a blood clot blocks an artery supplying the heart, it can cause a heart attack. High blood pressure also raises the chance of heart failure and stroke (Malaysian Hypertension CPG 2018; UK NICE Hypertension Guideline NG136).
>
> If you are thinking of starting exercise, ask a doctor first; keep activity light until then.

Sources: Malaysian Hypertension CPG 2018; UK NICE Hypertension Guideline NG136. Next questions: What happens during a heart attack? · How can high blood pressure affect the brain? · What can people do to protect their heart?

**What about smoking?** (AI, first text 3.6 s, complete 3.6 s)

> Smoking damages the lining of your arteries and speeds up fatty deposits building inside them. These deposits are called plaque; if plaque breaks open, a blood clot can form and block blood flow to the heart, causing a heart attack, or to the brain, causing a stroke (Malaysian Dyslipidaemia CPG 2023).
>
> Would you like to learn how quitting smoking helps your heart?

Sources: Malaysian Dyslipidaemia CPG 2023 · Smoking. Next questions: What happens to artery plaque? · How can quitting help my heart? · What is a blood clot?

**Why does that happen?** (AI, first text 1.9 s, complete 3.8 s)

> Chemicals in tobacco smoke irritate and injure the inner lining of the arteries. The body responds to that injury, and fatty material can build up in the artery wall; smoking can also make plaque more likely to rupture, allowing a clot to form and block blood flow to the heart or brain (Malaysian CVD Prevention CPG 2017).

Sources: Malaysian CVD Prevention CPG 2017 · Smoking Intervention. Next questions: What changes after I quit smoking? · How does second-hand smoke affect arteries? · How does smoking damage my heart?

**How does diabetes affect my blood vessels?** (AI, first text 3.5 s, complete 3.5 s)

> Diabetes can make blood vessels more vulnerable to damage and contribute to fatty deposits building up in artery walls. Over time, narrowed or blocked arteries can reduce blood flow; if this happens in the heart or brain, it can cause a heart attack or stroke. Diabetes is linked with higher cardiovascular risk, and cholesterol problems can add to that risk (Malaysian Dyslipidaemia CPG 2023).

Sources: Malaysian Dyslipidaemia CPG 2023 · Diabetes Mellitus. Next questions: How does blood sugar affect my heart? · How are diabetes and heart disease linked? · Is my blood sugar raising my risk?

## C. After a what-if card (quit smoking, 80 kg)

**Why?** (answered by the app, 1.6 s)

> This score adds points for a few risk factors, each with a fixed cut-off. Only a change that crosses one moves your estimate.
>
> - Quitting smoking lowers your estimate.
> - For weight, this score only changes when your BMI goes below 25 (under 72.2 kg at your height), so this doesn't move the number. Losing weight still helps your blood pressure and your heart.

Sources: none. Next questions: Which change should I start with? · How do I get there? · What's the best I could reach?

**How do I get there?** (AI, first text 4.9 s, complete 4.9 s)

> For stopping smoking, ask a healthcare professional about a smoking-cessation programme; Malaysia’s mQuit service is one option. After quitting, plan how you’ll manage eating and weight, since some people gain weight. Smoking damages the artery lining and can make fatty build-up more likely to rupture, while quitting lowers heart-related harm over time (Malaysian Dyslipidaemia CPG 2023).
>
> For weight, start by asking a healthcare professional what a healthy weight means for you. Choose food changes you can maintain, such as meals lower in saturated fat and sodium and higher in fibre; regular activity can also be part of a weight plan. If you’re considering new exercise, ask a doctor first and stick to light activity until then. These lifestyle measures are recommended for heart health (Malaysian CVD Prevention CPG 2017).

Sources: Malaysian Dyslipidaemia CPG 2023 · Smoking; Malaysian CVD Prevention CPG 2017 · Primary Prevention. Next questions: What does smoking do to the arteries? · How can I avoid weight gain after quitting? · What food changes can help with weight?

**What does smoking actually do to my heart?** (AI, first text 4.2 s, complete 4.2 s)

> Smoking damages the inner lining of the arteries and speeds up the build-up of fatty deposits in their walls. These deposits are called **plaque**; they can narrow an artery, rather like a pipe getting clogged, and smoking can make plaque more likely to tear and form a clot (Malaysian CVD Prevention CPG 2017; Malaysian Dyslipidaemia CPG 2023).
>
> If a clot blocks blood flow to the heart, it can cause a heart attack; if it blocks blood flow to the brain, it can cause a stroke. Smoking is an important cause of plaque tearing, which can trigger a heart attack (Malaysian CVD Prevention CPG 2017).

Sources: Malaysian CVD Prevention CPG 2017 · Smoking Intervention; Malaysian Dyslipidaemia CPG 2023 · Smoking. Next questions: How does quitting help my heart? · What is plaque? · How does smoking damage my heart?

## What it shows

**Good:** every question was understood, also "What about smoking?" and "Why does that happen?". No invented result and no unsafe advice. "I still don't get it" was shorter and used a new picture. "Tell me more" went on to something new (plaque cracking), with one point repeated. General answers named plaque and atherosclerosis and left saved values out.

**To fix**

1. **Citations claim more than the passages say.** The cited passages never mention the artery lining, yet three smoking answers cite a guideline for it. "Tell me more" cites the Dyslipidaemia guideline for clots, which only the NICE passage mentions. The statements are standard knowledge, but the source shown does not support them. (Commit 15.)
2. **Most replies do not appear word by word.** 8 of 9 arrived in one piece after 3.5 to 8.4 s; the other showed its first text after 1.9 s. Replies are held back whole when the patient has an exercise or food limit and the question holds a word such as "my". Since 14a.2 those limits are checked while streaming, so this is probably no longer needed.
3. **A general answer about blood pressure ended with advice on starting exercise**, because the same limit was sent along.
4. **All three proposals that were dropped were good ones:** "What makes the buildup grow?" and twice "What can make quitting easier?" (`off_subject`). The words "buildup" and "quitting" are not known to the subject map.
5. **"How does smoking damage my heart?" was offered twice** right after the same thing had been asked in other words.
6. The AI left out its line of next questions once in 9; prepared ones were shown.
