"""Pick a backend per document. Deterministic rules run first (free, offline).
The LLM runs only when rules are low-confidence AND a key is configured, so a
new/unknown vendor layout still gets extracted instead of silently failing.

The LLM provider is interchangeable. Pass an llm_extractor.LLMConfig as
llm_config to use a specific provider/key/model (e.g. from the Streamlit UI);
omit it to read provider + key from the environment.
"""
from . import pdf_reader, rule_extractor, llm_extractor

CONF_THRESHOLD = 0.7


def extract_file(path, allow_llm=True, llm_config=None):
    full, lines = pdf_reader.read_pdf_text(path)
    rec = rule_extractor.extract(full, lines, path)

    if rec["confidence"] >= CONF_THRESHOLD or not allow_llm \
            or not llm_extractor.available(llm_config):
        return rec

    try:
        llm_rec = llm_extractor.extract(full, lines, path, config=llm_config)
        # keep whichever is more confident
        return llm_rec if llm_rec["confidence"] > rec["confidence"] else rec
    except Exception as e:
        rec["notes"] = (rec.get("notes", "") + f"; LLM fallback failed: {e}").strip("; ")
        return rec
