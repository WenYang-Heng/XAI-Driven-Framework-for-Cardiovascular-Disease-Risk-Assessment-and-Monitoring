"""Clinical practice guidelines indexed for chatbot retrieval (RAG).

Only patient-relevant page ranges are indexed. Pharmacological chapters, dosing tables,
emergency drug management, appendices and references are deliberately excluded because the
chatbot is patient-facing and must not give medication advice. Any remaining chunk that
mentions drugs or doses is also dropped at build time (see guideline_text.is_drug_content).

Page numbers below are the *printed* page numbers in each guideline; `page_offset` is the
number of extra PDF pages before printed page 1 (pdf_page = printed_page + page_offset).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class GuidelineSource:
    id: str
    filename: str
    title: str
    short_name: str
    page_offset: int
    # Empty until someone has read the PDF and chosen the patient-relevant pages; the builder skips it until then.
    include_pages: tuple[tuple[int, int], ...]
    # Hand-written renderings of tables that PDF text extraction garbles: (printed page, section, text).
    table_passages: tuple[tuple[int, str, str], ...] = ()


ALL_GUIDELINE_SOURCES: tuple[GuidelineSource, ...] = (
    GuidelineSource(
        id="msh_hypertension_2018",
        filename="MSH Hypertension CPG 2018 V3.8 FA.pdf",
        title="Malaysian CPG: Management of Hypertension, 5th Edition (2018)",
        short_name="Malaysian Hypertension CPG 2018",
        page_offset=0,
        include_pages=(
            (3, 3),  # Key messages
            (26, 41),  # Definition, classification, BP measurement, assessment, lifestyle management
            (61, 99),  # Special groups (targets and context; drug passages filtered out)
        ),
        table_passages=(
            (
                28,
                "Table 1-A Classification of Clinic Blood Pressure Levels in Adults",
                "Blood pressure categories for adults measured in the clinic (systolic/diastolic, mmHg): "
                "Optimal: below 120 and below 80. Normal: 120-129 and/or 80-84. "
                "At risk blood pressure: 130-139 and/or 85-89. "
                "Hypertension stage 1 (mild): 140-159 and/or 90-99. Stage 2 (moderate): 160-179 and/or 100-109. "
                "Stage 3 (severe): 180 or higher and/or 110 or higher. "
                "Isolated systolic hypertension: systolic 140 or higher with diastolic below 90. "
                "Hypertension is diagnosed when readings of 140/90 or higher persist, taken on at least two separate occasions.",
            ),
            (
                28,
                "Table 1-B Staging Hypertension with Clinic, Home and Ambulatory Readings",
                "Home or daytime ambulatory blood pressure averages use lower cut-offs than clinic readings. "
                "Stage 1 hypertension: clinic 140/90 or higher, or home/ambulatory average 135/85 or higher. "
                "Stage 2 hypertension: clinic 160/100 or higher, or home/ambulatory average 150/95 or higher. "
                "Severe hypertension: clinic systolic 180 or higher or diastolic 110 or higher.",
            ),
            (
                38,
                "Table 3-E Recommended Follow-Up Based on Initial Blood Pressure",
                "How soon to follow up after an initial adult blood pressure reading (mmHg): "
                "below 120/80: recheck in one year. 120-139 and 80-89: assess overall cardiovascular risk and recheck within 3-6 months. "
                "140-159 and/or 90-99: confirm within two months. 160-179 and/or 100-109: evaluate within one month. "
                "180-209 and/or 110-119: evaluate within one week. 210/120 or higher: needs assessment at the same visit.",
            ),
        ),
    ),
    GuidelineSource(
        id="cvd_prevention_2017",
        filename="ABC_NHAM_CPG_PrevCVD_CvrBckPg_170707_Outline.pdf",
        title="Malaysian CPG: Primary & Secondary Prevention of Cardiovascular Disease (2017)",
        short_name="Malaysian CVD Prevention CPG 2017",
        page_offset=1,
        include_pages=(
            (24, 82),  # Epidemiology, risk estimation, risk factors, nutrition, activity, smoking, weight
            (112, 132),  # Adherence, community measures, traditional medicine, myths and FAQs
        ),
    ),
    GuidelineSource(
        id="dyslipidaemia_2023",
        filename="e-CPG_on_Dyslipidaemia_2023_6th_Ed.pdf",
        title="Malaysian CPG: Management of Dyslipidaemia, 6th Edition (2023)",
        short_name="Malaysian Dyslipidaemia CPG 2023",
        page_offset=2,
        include_pages=(
            (11, 52),  # Key messages, lipid measurement, risk, therapeutic lifestyle changes
            (65, 89),  # Prevention, specific conditions and groups, adherence, FAQs (drug passages filtered)
        ),
    ),
    # Not in the repo yet: put the PDF in app/knowledge/guidelines/ (see its README), read it, set include_pages
    # to the patient-relevant printed pages and page_offset, then rebuild the index. Until then they are skipped.
    GuidelineSource(
        id="t2dm_2020",
        filename="CPG_Management_of_T2DM_2020_6th_Ed.pdf",
        title="Malaysian CPG: Management of Type 2 Diabetes Mellitus, 6th Edition (2020)",
        short_name="Malaysian T2DM CPG 2020",
        page_offset=0,
        include_pages=(),
    ),
    GuidelineSource(
        id="tobacco_2016",
        filename="CPG_Treatment_of_Tobacco_Use_Disorder_2016.pdf",
        title="Malaysian CPG: Treatment of Tobacco Use Disorder (2016)",
        short_name="Malaysian Tobacco Use Disorder CPG 2016",
        page_offset=0,
        include_pages=(),
    ),
    GuidelineSource(
        id="mdg_2020",
        filename="Malaysian_Dietary_Guidelines_2020.pdf",
        title="Malaysian Dietary Guidelines 2020",
        short_name="Malaysian Dietary Guidelines 2020",
        page_offset=0,
        include_pages=(),
    ),
)

# Guidelines in the retrieval corpus (chatbot and action plans). Sources whose PDF is missing, or whose
# include_pages are not set yet, are skipped by the index builder.
ACTIVE_SOURCE_IDS = ("msh_hypertension_2018", "cvd_prevention_2017", "dyslipidaemia_2023", "t2dm_2020", "tobacco_2016", "mdg_2020")

GUIDELINE_SOURCES = tuple(source for source in ALL_GUIDELINE_SOURCES if source.id in ACTIVE_SOURCE_IDS)
SOURCES_BY_ID = {source.id: source for source in ALL_GUIDELINE_SOURCES}
