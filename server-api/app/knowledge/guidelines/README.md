# Guideline PDFs (not committed)

Put the clinical practice guideline PDFs here, then rebuild the retrieval index used by the chatbot and the
action plans:

    .venv/Scripts/python -m scripts.build_guideline_index

The PDFs are copyrighted, so this folder's PDFs and the built index (`../index/`) are gitignored.
Each file's expected name and the pages that are indexed are in `app/services/guideline_sources.py`.

| Guideline | Expected file name | Status |
| --- | --- | --- |
| Malaysian Hypertension CPG 2018 | `MSH Hypertension CPG 2018 V3.8 FA.pdf` | indexed |
| Malaysian CVD Prevention CPG 2017 | `ABC_NHAM_CPG_PrevCVD_CvrBckPg_170707_Outline.pdf` | indexed |
| Malaysian Dyslipidaemia CPG 2023 | `e-CPG_on_Dyslipidaemia_2023_6th_Ed.pdf` | indexed |
| Malaysian T2DM CPG 2020 | `CPG_Management_of_T2DM_2020_6th_Ed.pdf` | **missing**: add the PDF and set `include_pages` |
| Malaysian Tobacco Use Disorder CPG 2016 | `CPG_Treatment_of_Tobacco_Use_Disorder_2016.pdf` | **missing**: add the PDF and set `include_pages` |
| Malaysian Dietary Guidelines 2020 | `Malaysian_Dietary_Guidelines_2020.pdf` | **missing**: add the PDF and set `include_pages` |

Only patient-relevant page ranges are indexed (no drug chapters); chunks that mention drugs or doses are
dropped at build time. Do not paste guideline text into the code by hand.
