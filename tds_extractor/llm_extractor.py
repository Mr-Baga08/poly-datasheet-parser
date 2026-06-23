"""Vendor-agnostic, provider-agnostic LLM fallback.

When the rule extractor is unsure, the raw datasheet text is handed to an LLM
with a strict JSON schema. The provider is interchangeable: Anthropic, OpenAI,
Google Gemini, or any OpenAI-compatible endpoint (OpenRouter, Together, Groq,
Azure, a local vLLM/Ollama server, etc.). The user supplies provider + API key
+ model, either via environment variables or at runtime (e.g. from the
Streamlit UI).

All calls go over plain HTTPS (stdlib urllib) so no provider SDK is required.
The output record matches the rule extractor exactly, so the rest of the
pipeline does not care which backend produced it.
"""
import json
import os
import re
import urllib.request
import urllib.error
from dataclasses import dataclass

from . import schema as S

# --- Provider configuration ------------------------------------------------
DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-4-6",
    "openai": "gpt-4o-mini",
    "gemini": "gemini-1.5-flash",
    "openai_compatible": "",      # user must name the model
}

DEFAULT_BASE_URLS = {
    "anthropic": "https://api.anthropic.com/v1/messages",
    "openai": "https://api.openai.com/v1/chat/completions",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/models",
    "openai_compatible": "",      # user supplies, e.g. https://openrouter.ai/api/v1/chat/completions
}


@dataclass
class LLMConfig:
    provider: str = "anthropic"          # anthropic | openai | gemini | openai_compatible
    api_key: str = ""
    model: str = ""
    base_url: str = ""                   # only needed for openai_compatible
    max_tokens: int = 1500

    @classmethod
    def from_env(cls):
        provider = os.environ.get("TDS_LLM_PROVIDER", "anthropic").lower()
        key = (os.environ.get("TDS_LLM_API_KEY")
               or os.environ.get("ANTHROPIC_API_KEY")
               or os.environ.get("OPENAI_API_KEY")
               or os.environ.get("GEMINI_API_KEY")
               or os.environ.get("GOOGLE_API_KEY") or "")
        return cls(
            provider=provider,
            api_key=key,
            model=os.environ.get("TDS_LLM_MODEL", DEFAULT_MODELS.get(provider, "")),
            base_url=os.environ.get("TDS_LLM_BASE_URL", DEFAULT_BASE_URLS.get(provider, "")),
        )

    def resolved_model(self):
        return self.model or DEFAULT_MODELS.get(self.provider, "")

    def resolved_base_url(self):
        return self.base_url or DEFAULT_BASE_URLS.get(self.provider, "")


_CANON_LABELS = [lbl for _, lbl, _ in S.PROPERTIES] + ["Slip/ Anti Block", "Heat Stabilizer"]

_PROMPT = """You extract structured data from a polymer (PE) technical datasheet.
Return ONLY a JSON object, no prose, no markdown fences.

Schema:
{{
  "manufacturer": "<brand or producer name, e.g. RELIANCE, DOW, SABIC>",
  "grade": "<grade code, e.g. F18S010U>",
  "polymer": "<one of LLDPE, LDPE, HDPE, mLLDPE>",
  "properties": [
     {{"property":"<canonical label>","test_method":"<e.g. ASTM D1238 or null>",
       "unit":"<e.g. MPa, g/cc, g/10 min, kg/cm2, kg/m3, %, g or null>","value":"<number or MD/TD pair as written>"}}
  ]
}}

Rules:
- Use ONLY these canonical property labels where they apply: {labels}
- Preserve the value and unit EXACTLY as printed. Do NOT convert units.
- If a sheet prints both English and SI columns, use the SI (metric) value.
- For MD/TD pairs, format value as "MD/TD" (e.g. "13.0/14.0").
- For slip/antiblock use value YES or NIL. Omit a property if absent.

Datasheet text:
---
{text}
---"""


def available(config=None):
    cfg = config or LLMConfig.from_env()
    return bool(cfg.api_key)


# --- HTTP plumbing ---------------------------------------------------------
def _post(url, headers, payload):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"{e.code} {e.reason}: {body[:300]}") from None


def _call_anthropic(cfg, prompt):
    out = _post(
        cfg.resolved_base_url(),
        {"x-api-key": cfg.api_key, "anthropic-version": "2023-06-01",
         "content-type": "application/json"},
        {"model": cfg.resolved_model(), "max_tokens": cfg.max_tokens,
         "messages": [{"role": "user", "content": prompt}]},
    )
    return "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text")


def _call_openai(cfg, prompt):
    out = _post(
        cfg.resolved_base_url(),
        {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"},
        {"model": cfg.resolved_model(), "max_tokens": cfg.max_tokens,
         "messages": [{"role": "user", "content": prompt}],
         "response_format": {"type": "json_object"}},
    )
    return out["choices"][0]["message"]["content"]


def _call_gemini(cfg, prompt):
    url = f"{cfg.resolved_base_url()}/{cfg.resolved_model()}:generateContent?key={cfg.api_key}"
    out = _post(
        url, {"Content-Type": "application/json"},
        {"contents": [{"parts": [{"text": prompt}]}],
         "generationConfig": {"response_mime_type": "application/json"}},
    )
    cand = out["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in cand)


_DISPATCH = {
    "anthropic": _call_anthropic,
    "openai": _call_openai,
    "openai_compatible": _call_openai,   # same wire format, different base_url
    "gemini": _call_gemini,
}


def extract(full_text, lines, filename, config=None):
    cfg = config or LLMConfig.from_env()
    if not cfg.api_key:
        raise RuntimeError("no API key configured for the LLM fallback")
    caller = _DISPATCH.get(cfg.provider)
    if caller is None:
        raise RuntimeError(f"unknown LLM provider: {cfg.provider}")

    prompt = _PROMPT.format(labels=", ".join(_CANON_LABELS), text=full_text[:12000])
    raw = caller(cfg, prompt)
    raw = re.sub(r"^```(json)?|```$", "", raw.strip(), flags=re.I | re.M).strip()
    data = json.loads(raw)

    props = {}
    for i, p in enumerate(data.get("properties", [])):
        props[f"llm_{i}"] = {
            "label": p.get("property"),
            "method": p.get("test_method"),
            "unit": p.get("unit"),
            "value": "" if p.get("value") is None else str(p.get("value")),
        }
    rec = {
        "source_file": os.path.basename(filename),
        "manufacturer": (data.get("manufacturer") or "").upper() or None,
        "grade": data.get("grade"),
        "polymer": data.get("polymer"),
        "properties": props,
        "backend": f"llm:{cfg.provider}",
    }
    numeric = sum(1 for p in props.values() if re.search(r"\d", str(p["value"])))
    rec["confidence"] = 0.9 if (rec["manufacturer"] and rec["grade"] and numeric >= 4) else 0.6
    rec["needs_review"] = rec["confidence"] < 0.7
    rec["notes"] = f"extracted by LLM fallback ({cfg.provider})"
    return rec
