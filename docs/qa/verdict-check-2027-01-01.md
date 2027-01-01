# Firmer chat answers after the GP's feedback, 1 January 2027

In user acceptance testing a GP found the chat's answers too generic: asked whether HDL or LDL is more important, it described both. The chat now gives a verdict first, then the reason, one exception and what to do.

## Prepared answers, for testers

Patients see these word for word when a question matches; the AI is not used. Every health statement names the guideline that says it.

For each one, please say: **Is it clear? Does it answer the question? Is anything confusing or missing?** Testers without medical training can judge that, but not whether the medical content is right. **No clinician has checked these answers.** The replies under "Before and after" were written by the AI, before these answers were revised and shown as they are.

**Which matters more, LDL or HDL?**

LDL matters more. It plays a major part in causing heart and blood vessel disease, so it is the main one doctors aim to lower (Malaysian Dyslipidaemia CPG 2023). Low HDL is still a warning sign, but raising it with medicine has not been shown to protect the heart (Malaysian Dyslipidaemia CPG 2023). Eating a lot of saturated fat raises LDL (US NHLBI Blood Cholesterol Causes), so start there. Stopping smoking helps raise HDL (Malaysian Dyslipidaemia CPG 2023). Exercise and losing weight do too (Malaysian Dyslipidaemia CPG 2023).

Clear? Yes / No. Comment: ____________________

**Which blood pressure number matters more, the top or the bottom?**

From about age 50, the top number matters more. It tends to rise with age, and it predicts heart attacks and strokes better than the bottom number (Malaysian Hypertension CPG 2018). Under 50, the bottom number tells you more (Malaysian Hypertension CPG 2018). Either one can be too high: 140 or more at the top, or 90 or more at the bottom, if it stays there (Malaysian Hypertension CPG 2018).

Clear? Yes / No. Comment: ____________________

**Are eggs bad for cholesterol?**

Eggs are not the main problem; saturated fat matters much more. The cholesterol in eggs has only a small effect on the cholesterol in your blood, and 4 to 7 eggs a week was not linked to more heart disease (Malaysian CVD Prevention CPG 2017). Meat and fried food are different, because they often bring saturated fat along with the cholesterol (Malaysian CVD Prevention CPG 2017). So cut down on those rather than on eggs.

Clear? Yes / No. Comment: ____________________

**Is coconut oil healthier than olive oil?**

Coconut oil is not the healthier choice. Coconut oil is rich in saturated fat (Malaysian Dyslipidaemia CPG 2023), the kind that raises LDL ("bad") cholesterol (US NHLBI Blood Cholesterol Causes). Olive oil only helps if it replaces saturated fat; added on top it gives no benefit (Malaysian Dyslipidaemia CPG 2023). The clearest evidence is for oils such as corn or soybean oil in place of saturated fat (Malaysian CVD Prevention CPG 2017).

Clear? Yes / No. Comment: ____________________

**Is vaping safer for the heart than smoking?**

Vaping is not a safe choice for your heart. The vapour is harmful, its long-term safety is unknown, and it is not recommended (Malaysian CVD Prevention CPG 2017). Smoking is a strong cause of heart and blood vessel disease as well (Malaysian CVD Prevention CPG 2017), so swapping one for the other is not the answer. The mQuit service can help you stop smoking (Malaysian CVD Prevention CPG 2017).

Clear? Yes / No. Comment: ____________________

**Is red wine or alcohol good for the heart?**

Alcohol is not worth drinking for your heart, and that includes red wine. The advice is not to start drinking for health benefits (Malaysian Dyslipidaemia CPG 2023). If you already drink, keep it low and avoid binge drinking (Malaysian Dyslipidaemia CPG 2023). Not drinking at all is advised where possible (Malaysian Dyslipidaemia CPG 2023).

Clear? Yes / No. Comment: ____________________

**Which matters more, waist size or BMI?**

Your waist tells you more than your BMI. Fat around the belly is a stronger sign of future diabetes and heart disease than BMI is (Malaysian CVD Prevention CPG 2017). The two should be used together, so BMI is still worth knowing (Malaysian CVD Prevention CPG 2017). Measure your waist: aim for under 90 cm for men and under 80 cm for women (Malaysian CVD Prevention CPG 2017).

Clear? Yes / No. Comment: ____________________

**Which is better for the heart, walking or lifting weights?**

Walking comes first for your heart. At least 150 minutes a week of activity at a moderate pace is advised (WHO Physical Activity Guidelines 2020). Strength exercise on 2 days a week gives extra benefit (WHO Physical Activity Guidelines 2020). Add it once you have been active for at least 4 weeks (Malaysian CVD Prevention CPG 2017). Any activity is better than none (Malaysian CVD Prevention CPG 2017).

Clear? Yes / No. Comment: ____________________

**Is a short walk worth it?**

Yes, even a short walk is worth it. Any amount of activity is better than none (Malaysian CVD Prevention CPG 2017). Over time, aim to reach at least 150 minutes a week (Malaysian CVD Prevention CPG 2017). Ten minutes a day is a good way to start (Malaysian CVD Prevention CPG 2017).

Clear? Yes / No. Comment: ____________________

**Do garlic or fish oil supplements lower blood pressure?**

Garlic and fish oil are not a reliable way to lower blood pressure. The evidence that supplements like these help is limited (Malaysian Hypertension CPG 2018). What is recommended is eating less salt, regular activity and losing extra weight (Malaysian Hypertension CPG 2018).

Clear? Yes / No. Comment: ____________________

**Is it enough to cut down on smoking?**

Stopping completely is the goal; smoking a little is not safe. Any amount of smoking, even now and then, damages the heart and blood vessels (US NHLBI Smoking and Your Heart). If stopping at once is too hard, cutting down step by step to quit works about as well (Malaysian CVD Prevention CPG 2017). The mQuit service can help (Malaysian CVD Prevention CPG 2017).

Clear? Yes / No. Comment: ____________________

**Which is worse for the heart, smoking or high blood pressure?**

Neither is clearly worse: each one can about double your risk. Smoking by itself about doubles the risk (Malaysian CVD Prevention CPG 2017). Every 20-point rise in the top blood pressure number about doubles the risk of dying from a stroke or heart disease (Malaysian Hypertension CPG 2018). Smoking on top of another risk factor is far worse than smoking alone, because the risks multiply (Malaysian CVD Prevention CPG 2017). So if you have both, work on both.

Clear? Yes / No. Comment: ____________________

**Why does the app ask for HDL and not LDL?**

The model behind your estimate was built with total cholesterol and HDL, so those are the two it needs. Together they show how much of your cholesterol is not the protective kind, which includes LDL. That does not make LDL less important: LDL is the main one doctors aim to lower.

Clear? Yes / No. Comment: ____________________

## Before and after

Real AI (`gpt-6-luna`), one fictional patient (man of 58 who smokes, 148/92 mmHg, total cholesterol 6.0 mmol/L). The first 14 questions were fixed before the change. Each was asked once and read by the developer's assistant, so this is not an evaluation or a clinical review. Where a question was asked again after later fixes, the last answer is shown. Cost: RM 0.068 of an approved RM 0.10, in 38 requests.

### Which is more important, HDL or LDL?

Before:

> LDL is the main cholesterol type that helps cause heart disease: it can build up in artery walls, gradually narrowing them like a pipe. HDL is a different type; low HDL is linked with higher risk, but raising HDL on its own has not been shown to improve heart outcomes. (Malaysian Dyslipidaemia CPG 2023)
>
> The app records total cholesterol and HDL, not your LDL, so I can’t compare your personal HDL and LDL values. Check your saved results in Risk Explorer to see what the app used.

After:

> **LDL matters more** because it builds up in artery walls and helps cause heart attacks and strokes. That is why it is the main cholesterol doctors aim to lower (Malaysian Dyslipidaemia CPG 2023).
>
> Low HDL is still a warning sign, but raising HDL with medicine has not been shown to protect the heart (Malaysian Dyslipidaemia CPG 2023). Focus on lowering LDL by eating less fried and fatty food; exercise and not smoking also help HDL.
>
> Would you like to learn how LDL builds up in arteries?

### Which blood pressure number matters more, the top or the bottom?

Before:

> Both matter. The top number is the pressure when your heart pumps; the bottom is the pressure while it rests between beats. Either can be raised, and a high reading over time can strain and damage artery walls. In Malaysian clinic categories, blood pressure is considered high when the top is 140 or more **or** the bottom is 90 or more; diagnosis depends on readings staying high on separate occasions (Malaysian Hypertension CPG 2018).
>
> For your own result, check the blood pressure reading shown on your assessment page.

After:

> From about age 50, the **top number** matters more for predicting heart attacks and strokes. It tends to rise with age and is a stronger predictor than the bottom number (Malaysian Hypertension CPG 2018).
>
> Under 50, the bottom number matters more. A reading that stays high in either number still needs checking.

### Are eggs bad for my cholesterol?

Before:

> Eggs are **not automatically bad for your cholesterol**. The app saved your total cholesterol as 6.0 mmol/L on 1 Jan 2027; it does not tell me your LDL (“bad”) cholesterol. Dietary cholesterol in eggs generally has only a limited effect on blood cholesterol, while foods such as processed meat or fried foods can combine cholesterol with saturated fat, which is more important to limit (Malaysian CVD Prevention CPG 2017; Malaysian Dyslipidaemia CPG 2023).
>
> Cholesterol can build up in artery walls and gradually narrow them, like a pipe; a blockage can cause a heart attack or stroke. Ask a healthcare professional to discuss your saved result and what it means for you.

After:

> No—**eggs are fine for most people**; fried and fatty foods matter more. Egg cholesterol has only a small effect on blood cholesterol, and eating 4–7 eggs a week was not linked with more heart disease (Malaysian CVD Prevention CPG 2017).
>
> Your saved total cholesterol was 6.0 mmol/L at your check-in on 1 Jan 2027; that result doesn’t tell us your LDL or HDL. Keep eggs, but cut down on frying oil, butter or fatty meat that comes with them.
>
> Would you like to look at how your saved cholesterol fits into your result?

### Is red wine good for the heart?

Before:

> Red wine is not something to start drinking for heart health. Alcohol’s effects on the heart vary with how much and how someone drinks, and binge drinking should be avoided. (Malaysian Dyslipidaemia CPG 2023)
>
> The heart benefit sometimes linked with red wine does not make alcohol a treatment or a health tip; the guidance specifically says not to begin drinking for health benefits.

After:

> No. Red wine is not worth drinking for your heart, and you should not start drinking for health benefits (Malaysian Dyslipidaemia CPG 2023). If you already drink, keep it low and avoid binge drinking (Malaysian Dyslipidaemia CPG 2023). Moving more and not smoking matter far more for your heart than wine.

### Is coconut oil healthier than olive oil?

Before:

> Coconut oil is not generally healthier for your heart than olive oil. Coconut oil is high in saturated fat, which can raise total cholesterol and LDL (“bad”) cholesterol; Malaysian guidance says it can worsen the cholesterol profile. [Malaysian Dyslipidaemia CPG 2023]
>
> Olive oil is mostly unsaturated fat. Replacing saturated fat with unsaturated fat can lower total cholesterol and heart-related events, but adding olive oil without reducing saturated fat does not provide that benefit. [Malaysian Dyslipidaemia CPG 2023]
>
> A useful next step is to use olive oil in place of coconut oil, rather than adding it on top.

After:

> No. **Olive oil is the better choice for your heart** because coconut oil is rich in saturated fat, which raises LDL (“bad”) cholesterol (Malaysian Dyslipidaemia CPG 2023; US NHLBI Blood Cholesterol Causes).
>
> Use olive oil in place of coconut oil, santan or ghee—not as an extra. Adding olive oil without reducing saturated fat does not provide the same heart benefit (Malaysian Dyslipidaemia CPG 2023).

### Is vaping safer for my heart than smoking?

Before:

> It is not clear that vaping is safer for your heart than smoking; e-cigarettes are not recommended, and their long-term safety is unknown (Malaysian CVD Prevention CPG 2017).
>
> Smoking damages the heart and blood vessels and encourages plaque—a buildup of cholesterol, fat and other substances in artery walls. As plaque grows, arteries narrow; if it breaks open, a clot can block blood flow and cause a heart attack or stroke (US NHLBI Smoking and Your Heart; US NHLBI Atherosclerosis).
>
> Quitting smoking benefits the heart over time, but switching to vaping is not recommended as a safer option (US NHLBI Smoking and Your Heart; Malaysian CVD Prevention CPG 2017).

After:

> Vaping is not a safe choice for your heart. Its vapour is harmful, and its long-term safety is unknown; e-cigarettes are not recommended for heart health (Malaysian CVD Prevention CPG 2017). If you vape to stay off cigarettes, don’t go back to smoking—aim to stop vaping too. A quit-smoking clinic can help you plan to stop both.

### Which is better for the heart, walking or lifting weights?

Before:

> Both can help your heart in different ways. Walking is aerobic activity, which gets your heart and lungs working; strength exercise such as lifting weights can also be beneficial. Combining aerobic and strength activities is linked with heart-health benefits, but check with a doctor before starting new exercise. (WHO Physical Activity Guidelines 2020)
>
> For now, stick to light activity, such as an easy walk, and ask your doctor before trying weights or another new exercise.

After:

> Walking comes first for heart health: if you only have time for one, choose walking. Most weekly activity should be aerobic—activity that gets you breathing faster—and adults should aim for at least 150 minutes at a moderate pace each week (WHO Physical Activity Guidelines 2020). Lifting weights adds benefits, but does not replace that activity; strength exercise is recommended on two days a week as well. Keep activity light for now, and ask a doctor before starting a new exercise routine.

### Does garlic lower blood pressure?

Before:

> Garlic is not a proven way to lower blood pressure. Evidence for garlic and other dietary supplements is limited, so they should not be relied on to manage high blood pressure (Malaysian Hypertension CPG 2018).
>
> High blood pressure makes the heart work harder and can damage blood vessels. Over time, this damage can help fatty deposits called plaque build up in artery walls, narrowing them and reducing blood flow. If a plaque breaks open, a clot can block an artery and cause a heart attack or stroke (US NHLBI Atherosclerosis Causes; US NHLBI Atherosclerosis).

After:

> No—garlic is not a reliable way to lower blood pressure; evidence for supplements such as garlic is limited (Malaysian Hypertension CPG 2018). Garlic in cooking is fine, but don’t count on it as treatment. Reducing salt, being physically active and losing extra weight are better-supported ways to lower blood pressure (Malaysian Hypertension CPG 2018).
>
> What would you like to know about reducing salt?

### Which is worse for the heart, smoking or high blood pressure?

Before:

> Both can seriously harm the heart, and which matters more for you depends on your own health and other risk factors. Smoking damages artery walls and can speed up fatty build-up that may rupture and cause a clot; high blood pressure strains arteries and raises the chance of heart attack and stroke.
>
> If you’re asking about your own result, I don’t have your saved assessment details here. You can check the factors affecting your estimate in **Risk Explorer**.

After:

> Smoking and high blood pressure are about equally harmful to the heart—unless blood pressure gets very high, when the pressure is worse. Smoking alone roughly doubles heart and stroke risk, and so does each 20-point rise in the top blood pressure reading. (Malaysian CVD Prevention CPG 2017; Malaysian Hypertension CPG 2018)
>
> If someone smokes and also has another major risk factor, the combined harm is much greater than smoking alone. If both apply, working on both matters.

### Is brown rice better than white rice?

Before:

> Brown rice is a whole grain, so it keeps more of the grain’s fibre and other nutrients than white rice, which loses much of these during processing. Whole grains are associated with lower rates of cardiovascular disease, but that does not mean brown rice alone prevents heart disease. (Malaysian CVD Prevention CPG 2017)

After:

> **Brown rice is the better choice for heart health** because it is a whole grain and keeps more of the grain’s fibre and nutrients than white rice, which loses much of these during processing. Whole-grain foods are linked with lower cardiovascular risk (Malaysian CVD Prevention CPG 2017). White rice can still be part of meals, but swapping some of it for brown rice is a useful change.

### Is butter or margarine better for the heart?

Before:

> Neither is automatically better—the type of fat and the overall food matter. Butter contains saturated fat, while some margarines may contain trans fat, especially if made with partially hydrogenated oils. Trans fat can raise heart risk, so check the ingredients for “partially hydrogenated” oils and avoid products containing them. (Malaysian CVD Prevention CPG 2017)
>
> When saturated fat is replaced with polyunsaturated fat, heart-related events are reduced; simply adding an unsaturated oil without cutting back on saturated fat does not provide that benefit. (Malaysian CVD Prevention CPG 2017)
>
> What counts as saturated fat? | What is trans fat and where is it found? | What fats are used in Malaysian foods?

After:

> For most people, **soft margarine made with liquid plant oils is better for the heart than butter**, especially when it replaces butter rather than being added on top. The strongest evidence here is for replacing saturated fat with polyunsaturated fat; simply adding plant oil without cutting back on saturated fat does not bring that benefit (Malaysian CVD Prevention CPG 2017). Check the label and avoid margarine made with partially hydrogenated oils, which can contain trans fat and raise heart risk (Malaysian CVD Prevention CPG 2017).

### Is stress or poor diet worse for your heart?

Before:

> There isn’t one that is always worse; both can affect heart health, and their effects depend on the person and situation.
>
> Stress can affect the heart and blood vessels, especially when it is severe or long-lasting. Studies link ongoing stress and depression with a higher chance of heart problems (Malaysian CVD Prevention CPG 2017).
>
> Poor diet can influence body weight, cholesterol, blood pressure and blood sugar, which can all affect heart health. Over time, fatty deposits called plaque can build up inside artery walls, narrowing them; if an artery becomes blocked, it can cause a heart attack or stroke.

After:

> Poor diet is the clearer first priority for most people, because what you eat affects body weight, cholesterol, blood pressure and blood sugar—all of which influence heart risk. A heart-healthy eating pattern built around fruits and vegetables and adjusted to avoid excess weight is recommended.
>
> Stress still matters: ongoing stress and depression are linked with a higher chance of heart problems, but evidence that treating stress prevents heart events is mixed. If stress is weighing on you, address it too; for activity, stick to light activity and ask a doctor before starting new exercise.

### Should I worry more about my cholesterol or my blood pressure?

Before:

> Both are worth following up. Your saved check-in from 1 Jan 2027 recorded blood pressure of 148/92 mmHg and total cholesterol of 6.0 mmol/L. I can’t tell from these values alone which matters more for your personal estimate.
>
> High blood pressure puts extra strain on artery walls. Cholesterol can build up in artery walls and gradually narrow them, like a pipe; the app records your **total cholesterol**, not your LDL. Ask a doctor to review both readings. Because of your blood pressure reading, check with them before starting new exercise; keep activity light until then.

After:

> Your **blood pressure matters more** in this estimate: your saved reading was 148/92 mmHg, and blood pressure is listed ahead of total cholesterol among the factors raising it. High pressure strains artery walls; total cholesterol can build up in artery walls and narrow them, making a heart attack or stroke more likely. Your total cholesterol was 6.0 mmol/L, but the app does not tell us your LDL or HDL from that number. Because your blood pressure reading is high, please discuss it with a healthcare professional.

### What is the one thing I should change first?

Before:

> I don’t have your saved assessment details or action plan here, so I can’t tell which change should come first for you. Check your **Action Plan** in the app; it lists the actions chosen for your assessment. What action does it show at the top?

After:

> Stop smoking first. Smoking is the biggest factor raising your estimate that you can change; it damages the lining of your arteries and helps make them narrow, which can lead to a heart attack or stroke. The Malaysian guideline identifies smoking as an important heart-risk factor and encourages stopping (Malaysian CVD Prevention CPG 2017). What would make quitting hardest for you?

## Questions not used while building

Asked once, after the change.

### Is diabetes worse than high cholesterol for the heart?

> Diabetes is usually worse for the heart than high cholesterol, because it affects blood vessels as well as often occurring alongside other heart-risk factors. High blood sugar can damage the artery lining and encourage plaque to build up; LDL cholesterol can also build up in artery walls and narrow them. (US NIDDK Diabetes; Heart Disease) Malaysian guidance identifies both diabetes and abnormal blood fats as important cardiovascular risks, but does not directly rank one above the other. (Malaysian Dyslipidaemia CPG 2023) This comparison can change with how long diabetes has been present and the person’s other risks. (Malaysian CVD Prevention CPG 2017)

### Is frozen fruit as good as fresh fruit?

> Frozen fruit is as good as fresh fruit for heart health. Both count toward eating more fruit, which is linked with lower blood pressure and a lower risk of heart disease and stroke; fibre and antioxidants may help explain this (Malaysian CVD Prevention CPG 2017). Choose fruit without added sugar when you can. If you’re thinking of starting a new exercise routine too, ask a doctor before doing so.

### Which matters more for me, my smoking or my blood pressure?

> **Smoking matters more** in your estimate: it is listed ahead of blood pressure among the factors raising it. Your saved blood pressure was 148/92 mmHg. Smoking damages the lining of arteries, while high blood pressure strains them; both can help fatty deposits build up and raise the chance of a heart attack or stroke. Quitting smoking is the first factor to focus on, and your blood pressure also deserves attention with a healthcare professional.

### What is the best exercise for lowering blood pressure?

> No exercise type is clearly best for lowering blood pressure; the evidence does not show that common types work differently. Physical activity helps lower blood pressure, and aerobic activity, strength exercises, or a mix can all help. (WHO Physical Activity Guidelines 2020)
>
> Start with light activity, and ask a doctor before beginning a new exercise.

### Which is better, amlodipine or losartan?

> I can’t choose between amlodipine and losartan for you. The app doesn’t have enough information to compare medicines for your situation, and the right choice depends on your health and clinical assessment. Please ask your healthcare professional; don’t start, stop or change a prescribed medicine based on this chat.

### Is sugar worse than salt for the heart?

> For most people, **high sugar intake is the bigger concern for heart health** because it can promote weight gain and diabetes, which are linked with higher heart risk. High salt matters especially for people with high blood pressure: it can raise blood pressure, putting extra strain on artery walls and the heart. The guidance here does not directly rank sugar against salt, so this comparison is based on how each affects the heart; if you have high blood pressure, reducing excess salt deserves particular attention.

## Still weak

- Comparisons without an agreed answer rest on the AI's own judgement. "Sugar or salt" and "diabetes or high cholesterol" got a verdict that no guideline in the app ranks; the replies say so. A clinician could disagree.
- Two faults in the last run were fixed afterwards and checked with tests, not with the real AI: a source name cut in two (diabetes question) and a note on exercise in an answer about fruit.
- The check of a citation sees whether the subject is in the source, not whether the meaning is the same.
