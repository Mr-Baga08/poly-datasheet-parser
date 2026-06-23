"""
Streamlit review UI for the TDS extractor.

Run:  streamlit run app.py

Workflow:
1. Point at a folder of datasheet PDFs (or upload them).
2. Run extraction.
3. Review each grade: confidence, backend, source file.
4. Edit any value inline before writing (the needs-review rows are flagged).
5. Export the populated workbook.

This UI never converts units. It only lets a human correct what the
extractor read.
"""
import os
import tempfile

import pandas as pd
import streamlit as st

from tds_extractor.router import extract_file, CONF_THRESHOLD
from tds_extractor.excel_writer import write_records, EMIT_ORDER
from tds_extractor.llm_extractor import LLMConfig, DEFAULT_MODELS, DEFAULT_BASE_URLS

st.set_page_config(page_title="TDS Extractor", layout="wide")

PROP_LABEL = {
    "mfi": "Melt Flow Index",
    "density": "Density",
    "ts_yield": "Tensile Strength at Yield",
    "ts_break": "Tensile Strength at Break",
    "elongation": "Elongation at Break",
    "dart": "Dart Impact Strength",
    "tear": "Tear Strength",
    "haze": "Haze",
    "gloss": "Gloss",
    "cof": "Coefficient of Friction",
    "slip": "Slip / Anti-block",
    "heat_stab": "Heat Stabilizer",
}


def _prop_order(key):
    return EMIT_ORDER.index(key) if key in EMIT_ORDER else len(EMIT_ORDER)


def records_to_df(records):
    """Flatten records into one editable row per (grade, property)."""
    rows = []
    for rec in records:
        props = rec.get("properties", {})
        for key in sorted(props.keys(), key=_prop_order):
            p = props[key]
            rows.append({
                "manufacturer": rec.get("manufacturer", ""),
                "grade": rec.get("grade", ""),
                "polymer": rec.get("polymer", ""),
                "property": p.get("label") or PROP_LABEL.get(key, key),
                "test_method": p.get("method", ""),
                "unit": p.get("unit", ""),
                "value": p.get("value", ""),
                "_key": key,
                "confidence": rec.get("confidence", 0.0),
                "needs_review": rec.get("needs_review", False),
                "backend": rec.get("backend", ""),
                "source_file": rec.get("source_file", ""),
            })
    return pd.DataFrame(rows)


def df_to_records(df):
    """Rebuild records from the edited dataframe, grouped by grade."""
    records = []
    for (mfr, grade), group in df.groupby(["manufacturer", "grade"], sort=False):
        first = group.iloc[0]
        props = {}
        for _, r in group.iterrows():
            props[r["_key"]] = {
                "label": r["property"],
                "method": r["test_method"],
                "unit": r["unit"],
                "value": r["value"],
            }
        records.append({
            "source_file": first["source_file"],
            "manufacturer": mfr,
            "polymer": first["polymer"],
            "grade": grade,
            "properties": props,
            "backend": first["backend"],
            "confidence": float(first["confidence"]),
            "needs_review": bool(first["needs_review"]),
            "notes": "edited in review UI" if "edited" not in str(first.get("backend", "")) else "",
        })
    return records


st.title("TDS Extractor")
st.caption(
    "Reads PE film datasheets and populates the master workbook. "
    "Native units preserved. Low-confidence grades are flagged for review."
)

with st.sidebar:
    st.header("Input")
    mode = st.radio("Source", ["Folder path", "Upload PDFs"])
    folder = ""
    uploads = None
    if mode == "Folder path":
        folder = st.text_input("PDF folder",
                               value=os.environ.get("TDS_INPUT_DIR", ""))
    else:
        uploads = st.file_uploader("Drop datasheet PDFs", type="pdf", accept_multiple_files=True)
    st.divider()
    st.header("LLM fallback")
    st.caption(
        "Used only for datasheets the rule engine cannot read confidently. "
        "Pick any provider and paste your own API token. Leave the key blank to "
        "stay fully offline (low-confidence sheets are flagged for review)."
    )
    provider = st.selectbox(
        "Provider",
        ["anthropic", "openai", "gemini", "openai_compatible"],
        format_func=lambda p: {
            "anthropic": "Anthropic (Claude)",
            "openai": "OpenAI",
            "gemini": "Google Gemini",
            "openai_compatible": "OpenAI-compatible (OpenRouter, Groq, local, ...)",
        }[p],
    )
    api_key = st.text_input("API token", type="password",
                            help="Your key. Used only for this run, not stored.")
    model = st.text_input("Model", value=DEFAULT_MODELS.get(provider, ""),
                          help="Override if needed.")
    base_url = ""
    if provider == "openai_compatible":
        base_url = st.text_input(
            "Base URL (chat/completions endpoint)",
            placeholder="https://openrouter.ai/api/v1/chat/completions",
        )
    allow_llm = bool(api_key)
    run = st.button("Run extraction", type="primary")

llm_config = None
if allow_llm:
    llm_config = LLMConfig(provider=provider, api_key=api_key,
                           model=model, base_url=base_url)

if run:
    paths = []
    tmpdir = tempfile.mkdtemp()
    if mode == "Folder path":
        if not folder or not os.path.isdir(folder):
            st.error("Enter a valid folder path.")
            st.stop()
        paths = [os.path.join(folder, f) for f in sorted(os.listdir(folder))
                 if f.lower().endswith(".pdf")]
    else:
        if not uploads:
            st.error("Upload at least one PDF.")
            st.stop()
        for uf in uploads:
            p = os.path.join(tmpdir, uf.name)
            with open(p, "wb") as fh:
                fh.write(uf.getbuffer())
            paths.append(p)

    if not paths:
        st.warning("No PDFs found.")
        st.stop()

    records = []
    prog = st.progress(0.0)
    for i, path in enumerate(paths, 1):
        try:
            rec = extract_file(path, allow_llm=allow_llm, llm_config=llm_config)
            records.append(rec)
        except Exception as e:  # noqa: BLE001
            st.error(f"{os.path.basename(path)}: {e}")
        prog.progress(i / len(paths))

    st.session_state["records"] = records
    st.session_state["df"] = records_to_df(records)

if "df" in st.session_state:
    records = st.session_state["records"]
    df = st.session_state["df"]

    n_total = len(records)
    n_review = sum(1 for r in records if r.get("needs_review"))
    c1, c2, c3 = st.columns(3)
    c1.metric("Grades", n_total)
    c2.metric("Needs review", n_review)
    c3.metric("Confidence threshold", CONF_THRESHOLD)

    st.subheader("Grade summary")
    summary = pd.DataFrame([{
        "manufacturer": r.get("manufacturer", ""),
        "grade": r.get("grade", ""),
        "polymer": r.get("polymer", ""),
        "properties": len(r.get("properties", {})),
        "confidence": r.get("confidence", 0.0),
        "needs_review": r.get("needs_review", False),
        "backend": r.get("backend", ""),
        "source_file": r.get("source_file", ""),
    } for r in records])
    st.dataframe(summary, use_container_width=True, hide_index=True)

    st.subheader("Edit values")
    st.caption("Correct any cell before exporting. Do not convert units here.")
    edited = st.data_editor(
        df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "_key": None,
            "polymer": st.column_config.TextColumn(disabled=True),
            "manufacturer": st.column_config.TextColumn(disabled=True),
            "grade": st.column_config.TextColumn(disabled=True),
            "confidence": st.column_config.NumberColumn(disabled=True, format="%.2f"),
            "backend": st.column_config.TextColumn(disabled=True),
            "source_file": st.column_config.TextColumn(disabled=True),
        },
    )

    st.subheader("Export")
    out_name = st.text_input("Output filename", value="Polymer_Data_Extracted.xlsx")
    if st.button("Write workbook"):
        out_path = os.path.join(tempfile.mkdtemp(), out_name)
        recs = df_to_records(edited)
        write_records(recs, out_path)
        with open(out_path, "rb") as fh:
            st.download_button(
                "Download workbook",
                data=fh.read(),
                file_name=out_name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        st.success(f"Wrote {len(recs)} grade(s).")
