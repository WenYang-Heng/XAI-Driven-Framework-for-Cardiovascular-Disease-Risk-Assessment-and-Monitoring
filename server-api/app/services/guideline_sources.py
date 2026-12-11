"""Clinical practice guidelines indexed for chatbot retrieval (RAG).

Only patient-relevant page ranges are indexed. Pharmacological chapters, dosing tables,
emergency drug management, appendices and references are deliberately excluded because the
chatbot is patient-facing and must not give medication advice. Any remaining chunk that
mentions drugs or doses is also dropped at build time (see guideline_text.is_drug_content).

Page numbers below are the *printed* page numbers in each guideline; `page_offset` is the
number of extra PDF pages before printed page 1 (pdf_page = printed_page + page_offset).
For PDFs without extractable printed page numbers (NICE, WHO physical activity) the PDF
page numbers are used with page_offset=0.

Malaysian CPGs are the local reference. International guidelines (WHO, NICE, ESC, ACC/AHA)
add evidence the Malaysian ones lack; when they disagree on a number, the chatbot names both
(see chatbot_ai_service). Action plans only use Malaysian sources (MALAYSIAN_SOURCE_IDS).
"""

from dataclasses import dataclass

MALAYSIA = "Malaysia"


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
    # Who issued it, shown to patients when guidelines from different places disagree.
    region: str = MALAYSIA
    # Where the PDF comes from (for whoever rebuilds the index).
    source_url: str = ""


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
    GuidelineSource(
        id="t2dm_2020",
        filename="CPG_Management_of_T2DM_2020_6th_Ed.pdf",
        title="Malaysian CPG: Management of Type 2 Diabetes Mellitus, 6th Edition (2020)",
        short_name="Malaysian T2DM CPG 2020",
        page_offset=2,
        include_pages=(
            (17, 30),  # The disease in Malaysia, screening, diagnosis (HbA1c, glucose), CV risk estimation
            (35, 53),  # Diabetes education, team approach, targets for control, lifestyle modification
            (82, 94),  # Monitoring (self-monitoring, HbA1c checks); medication passages filtered out
        ),
        source_url="https://www.moh.gov.my/ (CPG > Endocrine); copy used: medic.usm.my",
    ),
    # Not downloadable automatically (moh.gov.my blocks scripted downloads): put the PDF in
    # app/knowledge/guidelines/, read it, set include_pages and page_offset, then rebuild the index.
    GuidelineSource(
        id="tobacco_2016",
        filename="CPG_Treatment_of_Tobacco_Use_Disorder_2016.pdf",
        title="Malaysian CPG: Treatment of Tobacco Use Disorder (2016)",
        short_name="Malaysian Tobacco Use Disorder CPG 2016",
        page_offset=0,
        include_pages=(),
        source_url="https://www.moh.gov.my/ (CPG > Psychiatry & Mental Health)",
    ),
    GuidelineSource(
        id="mdg_2020",
        filename="Malaysian_Dietary_Guidelines_2020.pdf",
        title="Malaysian Dietary Guidelines 2020",
        short_name="Malaysian Dietary Guidelines 2020",
        page_offset=0,
        include_pages=(),
        source_url="https://nutrition.moh.gov.my/",
    ),
    # ---- International evidence-based guidelines ----
    GuidelineSource(
        id="who_pa_2020",
        filename="WHO_Physical_Activity_Sedentary_Behaviour_2020.pdf",
        title="WHO Guidelines on Physical Activity and Sedentary Behaviour (2020)",
        short_name="WHO Physical Activity Guidelines 2020",
        page_offset=0,  # PDF pages
        include_pages=(
            (10, 24),  # Executive summary: recommendations for every age group
            (42, 56),  # Adults and older adults: recommendations, evidence and good practice statements
            (62, 69),  # Adults and older adults with chronic conditions (hypertension, type 2 diabetes)
        ),
        region="WHO (international)",
        source_url="https://iris.who.int/handle/10665/336656 (CC BY-NC-SA 3.0 IGO)",
    ),
    GuidelineSource(
        id="who_salt_2025",
        filename="WHO_Lower_Sodium_Salt_Substitutes_2025.pdf",
        title="WHO Guideline: Use of Lower-Sodium Salt Substitutes (2025)",
        short_name="WHO Salt Substitutes Guideline 2025",
        page_offset=16,
        include_pages=(
            (1, 3),  # Background and rationale (sodium, potassium and blood pressure)
            (24, 27),  # Recommendation, rationale and remarks (including who should avoid substitutes)
        ),
        region="WHO (international)",
        source_url="https://iris.who.int/ (ISBN 9789240105591, CC BY-NC-SA 3.0 IGO)",
    ),
    GuidelineSource(
        id="who_tobacco_2024",
        filename="WHO_Tobacco_Cessation_Guideline_2024.pdf",
        title="WHO Clinical Treatment Guideline for Tobacco Cessation in Adults (2024)",
        short_name="WHO Tobacco Cessation Guideline 2024",
        page_offset=18,
        include_pages=(
            (11, 16),  # Behavioural support and digital cessation interventions (medication chapters excluded)
            (25, 30),  # Traditional/complementary therapies, system-level interventions
        ),
        region="WHO (international)",
        source_url="https://iris.who.int/handle/10665/377825 (CC BY-NC-SA 3.0 IGO)",
    ),
    GuidelineSource(
        id="nice_ng136",
        filename="NICE_NG136_Hypertension_in_Adults.pdf",
        title="NICE Guideline NG136: Hypertension in Adults - Diagnosis and Management (UK)",
        short_name="UK NICE Hypertension Guideline NG136",
        page_offset=0,  # PDF pages
        include_pages=(
            (6, 16),  # Measuring blood pressure, diagnosing hypertension (home monitoring), assessment, lifestyle
            (46, 47),  # Terms used (stage definitions)
        ),
        region="United Kingdom (NICE)",
        source_url="https://www.nice.org.uk/guidance/ng136",
    ),
    GuidelineSource(
        id="nice_ng238",
        filename="NICE_NG238_CVD_Risk_Assessment_and_Reduction.pdf",
        title="NICE Guideline NG238: Cardiovascular Disease - Risk Assessment and Reduction (UK)",
        short_name="UK NICE CVD Risk Guideline NG238",
        page_offset=0,  # PDF pages
        include_pages=(
            (5, 18),  # Identifying and assessing CVD risk, lifestyle changes (diet, activity, weight, alcohol, smoking)
            (46, 46),  # Terms used
        ),
        region="United Kingdom (NICE)",
        source_url="https://www.nice.org.uk/guidance/ng238",
    ),
    # Publisher sites (OUP/ESC, AHA journals) block scripted downloads: download the PDF by hand, read it,
    # set include_pages to the lifestyle chapters only, then rebuild the index.
    GuidelineSource(
        id="esc_prevention_2021",
        filename="ESC_2021_CVD_Prevention_Guidelines.pdf",
        title="2021 ESC Guidelines on Cardiovascular Disease Prevention in Clinical Practice (Europe)",
        short_name="European ESC CVD Prevention Guidelines 2021",
        page_offset=0,
        include_pages=(),
        region="Europe (ESC)",
        source_url="https://doi.org/10.1093/eurheartj/ehab484",
    ),
    GuidelineSource(
        id="esc_hypertension_2024",
        filename="ESC_2024_Elevated_BP_and_Hypertension_Guidelines.pdf",
        title="2024 ESC Guidelines for the Management of Elevated Blood Pressure and Hypertension (Europe)",
        short_name="European ESC Blood Pressure Guidelines 2024",
        page_offset=0,
        include_pages=(),
        region="Europe (ESC)",
        source_url="https://doi.org/10.1093/eurheartj/ehae178 (open access, CC BY-NC-ND 4.0)",
    ),
    GuidelineSource(
        id="acc_aha_prevention_2019",
        filename="ACC_AHA_2019_Primary_Prevention_Guideline.pdf",
        title="2019 ACC/AHA Guideline on the Primary Prevention of Cardiovascular Disease (US)",
        short_name="US ACC/AHA Primary Prevention Guideline 2019",
        page_offset=0,
        include_pages=(),
        region="United States (ACC/AHA)",
        source_url="https://doi.org/10.1161/CIR.0000000000000678",
    ),
    GuidelineSource(
        id="aha_diet_2021",
        filename="AHA_2021_Dietary_Guidance.pdf",
        title="2021 AHA Dietary Guidance to Improve Cardiovascular Health (US)",
        short_name="US AHA Dietary Guidance 2021",
        page_offset=0,
        include_pages=(),
        region="United States (ACC/AHA)",
        source_url="https://doi.org/10.1161/CIR.0000000000001031",
    ),
)

# Guidelines in the retrieval corpus. Sources whose PDF is missing, or whose include_pages are not set yet,
# are skipped by the index builder.
ACTIVE_SOURCE_IDS = (
    "msh_hypertension_2018",
    "cvd_prevention_2017",
    "dyslipidaemia_2023",
    "t2dm_2020",
    "tobacco_2016",
    "mdg_2020",
    "who_pa_2020",
    "who_salt_2025",
    "who_tobacco_2024",
    "nice_ng136",
    "nice_ng238",
    "esc_prevention_2021",
    "esc_hypertension_2024",
    "acc_aha_prevention_2019",
    "aha_diet_2021",
)

GUIDELINE_SOURCES = tuple(source for source in ALL_GUIDELINE_SOURCES if source.id in ACTIVE_SOURCE_IDS)
SOURCES_BY_ID = {source.id: source for source in ALL_GUIDELINE_SOURCES}
# Action plans stay on the local guidelines so their targets match Malaysian practice.
MALAYSIAN_SOURCE_IDS = frozenset(source.id for source in GUIDELINE_SOURCES if source.region == MALAYSIA)
