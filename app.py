"""Throwaway Streamlit demo viewer for the Phase 1 pipeline (S0
conditioning + plain docTR OCR baseline).

This is NOT the real S5 UI from the design spec -- no confidence gating,
no FHIR export, no ensemble/arbitration. It's just a visual way to try
photographed pages against condition_image() + run_ocr() while the rest
of the pipeline is being built out. See spec Section 5 (Phased
Implementation).

Run with: streamlit run app.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import requests
import streamlit as st

from pipeline.conditioning import condition_image
from pipeline.extraction_medgemma import extract_fields
from pipeline.ocr_baseline import run_ocr
from pipeline.ocr_indic_easyocr import run_indic_ocr

st.set_page_config(page_title="Phase 1 OCR demo", layout="wide")
st.title("Phase 1 OCR demo")
st.caption(
    "S0 conditioning + plain docTR OCR only -- no ensemble, no arbitration, "
    "no FHIR export yet. Throwaway viewer, not the real S5 UI."
)

uploaded = st.file_uploader("Upload a photographed page", type=["png", "jpg", "jpeg"])

if uploaded is not None:
    with tempfile.NamedTemporaryFile(
        suffix=Path(uploaded.name).suffix, delete=False
    ) as tmp:
        tmp.write(uploaded.getvalue())
        tmp_path = tmp.name

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Original")
        st.image(uploaded)

    with st.spinner("Running S0 conditioning..."):
        conditioned = condition_image(tmp_path)

    with col2:
        st.subheader("Conditioned (S0 output)")
        st.image(conditioned, clamp=True)

    with st.spinner("Running docTR OCR (S1 baseline)..."):
        result = run_ocr(conditioned)

    with st.spinner("Running EasyOCR Hindi (Indic HTR spike)..."):
        indic_result = run_indic_ocr(conditioned)

    text_col1, text_col2 = st.columns(2)
    with text_col1:
        st.subheader("Recognized text -- docTR (Latin script)")
        st.text(result["text"] or "(no text detected)")
        with st.expander("Raw docTR export"):
            st.json(result["export"])

    with text_col2:
        st.subheader("Recognized text -- EasyOCR Hindi (Devanagari, spike)")
        st.caption(
            "Indic HTR spike (spec Section 6) -- printed-text-oriented model "
            "applied to handwriting, so expect real but imperfect accuracy. "
            "Not yet wired into S2 script routing or S3 extraction."
        )
        st.text(indic_result["text"] or "(no text detected)")

    st.subheader("Structured extraction (MedGemma prototype)")
    st.caption(
        "S3 prototype -- LLM-based extraction via local MedGemma/Ollama. "
        "No S2 arbitration yet, so this runs on raw docTR text; scispaCy/"
        "medspaCy baselines from the spec aren't wired in yet either."
    )
    if result["text"]:
        with st.spinner("Running MedGemma extraction..."):
            try:
                fields = extract_fields(result["text"])
            except requests.exceptions.RequestException as exc:
                fields = {"error": f"could not reach Ollama server: {exc}"}
        st.json(fields)
    else:
        st.info("No OCR text to extract from.")
else:
    st.info("Upload a photo to run it through S0 conditioning + docTR OCR.")
