# Guideline PDFs (not committed)

Put the clinical practice guideline PDFs here, then rebuild the retrieval index used by the chatbot and the
action plans:

    .venv/Scripts/python -m scripts.build_guideline_index

`--pdf-dir` can be repeated to read PDFs from several folders. The PDFs are copyrighted, so this folder's PDFs
and the built index (`../index/`) are gitignored. Each file's expected name, the pages that are indexed and
where to download it are in `app/services/guideline_sources.py`.

| Guideline | Expected file name | Status |
| --- | --- | --- |
| Malaysian Hypertension CPG 2018 | `MSH Hypertension CPG 2018 V3.8 FA.pdf` | indexed |
| Malaysian CVD Prevention CPG 2017 | `ABC_NHAM_CPG_PrevCVD_CvrBckPg_170707_Outline.pdf` | indexed |
| Malaysian Dyslipidaemia CPG 2023 | `e-CPG_on_Dyslipidaemia_2023_6th_Ed.pdf` | indexed |
| Malaysian T2DM CPG 2020 | `CPG_Management_of_T2DM_2020_6th_Ed.pdf` | indexed |
| WHO Physical Activity Guidelines 2020 | `WHO_Physical_Activity_Sedentary_Behaviour_2020.pdf` | indexed |
| WHO Salt Substitutes Guideline 2025 | `WHO_Lower_Sodium_Salt_Substitutes_2025.pdf` | indexed |
| WHO Tobacco Cessation Guideline 2024 | `WHO_Tobacco_Cessation_Guideline_2024.pdf` | indexed |
| UK NICE NG136 Hypertension | `NICE_NG136_Hypertension_in_Adults.pdf` | indexed |
| UK NICE NG238 CVD Risk | `NICE_NG238_CVD_Risk_Assessment_and_Reduction.pdf` | indexed |
| Malaysian Tobacco Use Disorder CPG 2016 | `CPG_Treatment_of_Tobacco_Use_Disorder_2016.pdf` | **missing**: add the PDF and set `include_pages` |
| Malaysian Dietary Guidelines 2020 | `Malaysian_Dietary_Guidelines_2020.pdf` | **missing**: add the PDF and set `include_pages` |
| ESC CVD Prevention 2021 | `ESC_2021_CVD_Prevention_Guidelines.pdf` | **missing**: add the PDF and set `include_pages` |
| ESC Elevated BP & Hypertension 2024 | `ESC_2024_Elevated_BP_and_Hypertension_Guidelines.pdf` | **missing**: add the PDF and set `include_pages` |
| ACC/AHA Primary Prevention 2019 | `ACC_AHA_2019_Primary_Prevention_Guideline.pdf` | **missing**: add the PDF and set `include_pages` |
| AHA Dietary Guidance 2021 | `AHA_2021_Dietary_Guidance.pdf` | **missing**: add the PDF and set `include_pages` |

The three original Malaysian CPGs were indexed from a local folder outside the repo; pass it with an extra
`--pdf-dir` when rebuilding, or copy them here.

Only patient-relevant page ranges are indexed (no drug chapters); chunks that mention drugs or doses are
dropped at build time. Do not paste guideline text into the code by hand. After changing the corpus, run
`scripts.eval_retrieval` and compare with `tests/rag_eval/results/`.
