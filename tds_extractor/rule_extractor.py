"""Deterministic, offline extractor. Turns one datasheet's text into a
normalized record. Handles the messy bits seen across vendors:
  - condition numbers embedded in names (190C, 2.16 kg, 38mm dart, 45 deg)
  - values that wrap onto the next line
  - vendors that split MD and TD into separate rows (Haldia)
  - slip / heat-stabilizer stated only in prose
"""
import os
import re
from . import schema as S


# ---------------------------------------------------------------------------
def _first_match(text, table):
    for name, patterns in table:
        if any(p.search(text) for p in patterns):
            return name
    return None


def detect_manufacturer(full_text):
    return _first_match(full_text, S.MANUFACTURERS)


def detect_polymer(full_text):
    return _first_match(full_text, S.POLYMER_RULES)


def detect_grade(full_text, filename):
    """Prefer a grade-like token that also appears in the file name."""
    base = os.path.splitext(os.path.basename(filename))[0].upper()
    fname_tokens = set(re.findall(r"[A-Z0-9]{4,10}", base))
    cands = [c for c in S.GRADE_RE.findall(full_text.upper())
             if c not in S.GRADE_STOPWORDS]
    for c in cands:                       # 1) appears in filename -> strongest signal
        if c in fname_tokens:
            return c
    for c in cands:                       # 2) otherwise first plausible token in text
        return c
    for t in fname_tokens:                # 3) fall back to filename
        if t not in S.GRADE_STOPWORDS:
            return t
    return None


# ---------------------------------------------------------------------------
_PAREN = re.compile(r"\([^)]*\)")
_IS_CODE = re.compile(r"\bIS\s*\d{3,5}(?:[:\-]\d+)?\b", re.I)
_TEMP = re.compile(r"\b\d+(?:\.\d+)?\s*(?:°|o)?\s*C\b", re.I)   # 190C, 23 oC  (strip before °C unit)
_COND_REST = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mm/min|mm|kg|cm|mil|µm|µ|μ|micron)\b"  # 2.16 kg, 38mm, 500 mm/min
    r"|\d+(?:\.\d+)?\s*°"                                          # angles: 45°
    r"|\bF\d+\b|\bI\d+\b",                                         # F50 (dart), I2 (MFI subscript)
    re.I,
)


def _norm_unit_spacing(line):
    return re.sub(r"/\s+", "/", line)     # "g/ mic" -> "g/mic"


def _clean_for_value(line):
    line = re.sub(r"^\s*\d{1,2}\s+(?=[A-Za-z])", " ", line)  # drop leading Sr.No / wrapped F-subscript first
    line = _PAREN.sub(" ", line)
    line = S.ASTM_RE.sub(" ", line)
    line = _IS_CODE.sub(" ", line)
    line = _TEMP.sub(" ", line)                  # temperatures before the °C unit
    line = S.UNIT_RE.sub(" ", _norm_unit_spacing(line))   # units before remaining conditions
    line = _COND_REST.sub(" ", line)
    return line


def _extract_value(line):
    cleaned = _clean_for_value(line)
    m = S.VALUE_RE.findall(cleaned)
    if not m:
        return None
    val = m[0].replace(" ", "")          # first surviving number / pair
    val = re.sub(r"\s*/\s*", "/", val)
    return val


def _dual_column(line):
    """Sheets that report English + SI side by side (Dow). Return (value, unit)
    from the SI column, which is what a metric shop wants. Returns None when the
    line is not an English+SI dual-column row."""
    if not S.ENG_UNIT_RE.search(line):
        return None
    pair_re = re.compile(
        r"(\d+(?:\.\d+)?)\s*(" + "|".join(re.escape(u) for u in S.UNIT_VOCAB) + r")(?![A-Za-z])",
        re.I)
    pairs = [(v, u) for v, u in pair_re.findall(line) if u.lower() in S.SI_UNITS]
    if not pairs:
        return None
    v, u = pairs[-1]   # SI column sits to the right of the English column
    u = S.UNIT_CANON.get(u.lower(), S.UNIT_CANON.get(u, u))
    return v, u


def _dup_column(line):
    """Lines like '480 % 480 %' or '540 g 540 g' (same value twice, Eng==SI).
    Return (value, unit) once."""
    pair_re = re.compile(
        r"(\d+(?:\.\d+)?)\s*(" + "|".join(re.escape(u) for u in S.UNIT_VOCAB) + r")(?![A-Za-z])",
        re.I)
    pairs = pair_re.findall(line)
    if len(pairs) == 2 and pairs[0][0] == pairs[1][0]:
        v, u = pairs[0]
        u = S.UNIT_CANON.get(u.lower(), S.UNIT_CANON.get(u, u))
        return v, u
    return None


def _extract_unit(line):
    matches = [m.strip() for m in S.UNIT_RE.findall(_norm_unit_spacing(_PAREN.sub(" ", line)))]
    matches = [m for m in matches if m != "-"]
    if not matches:
        return None
    # a bare temperature is the unit only for DSC melting point; otherwise prefer a real unit
    real = [m for m in matches if m.lower() != "°c"]
    pick = real[0] if real else matches[0]
    return S.UNIT_CANON.get(pick.lower(), S.UNIT_CANON.get(pick, pick))


def _extract_method(line):
    m = S.ASTM_RE.search(line)
    if not m:
        return None
    return re.sub(r"ASTM\s*D\s*", "ASTM D", m.group(0).upper())


def _match_property(line):
    if S.POLYMER_TITLE.search(line):     # product title / description, not a data row
        return None
    for key, patterns in S.PROP_SYNONYMS.items():
        if any(p.search(line) for p in patterns):
            return key
    return None


def _side(line):
    """Return 'MD', 'TD' or None for vendors that split the two directions."""
    if re.search(r"\(MD\s*/\s*TD\)|MD\s*/\s*TD", line):
        return None
    has_md = re.search(r"\bMD\b", line)
    has_td = re.search(r"\bTD\b", line)
    if has_md and not has_td:
        return "MD"
    if has_td and not has_md:
        return "TD"
    return None


def _value_and_unit(line):
    """Unified value+unit read. Handles English+SI dual columns (prefer SI),
    duplicated Eng==SI columns, and the normal single-column case."""
    d = _dual_column(line)
    if d:
        return d
    d = _dup_column(line)
    if d:
        return d
    return _extract_value(line), _extract_unit(line)


def _section_of(line):
    """If the line is a stacked-layout section header, return its family
    ('tensile', 'elongation', 'tear', '_ignore'); else None."""
    for fam, patterns in S.SECTION_HEADERS:
        if any(p.search(line) for p in patterns):
            return fam
    return None


def _is_subrow(line):
    """A bare direction/condition sub-row under a section header, e.g.
    'MD: Yield 1720 ...', 'TD 300 g', '1% Secant, MD ...'. Returns (side, cond)
    when the line carries no full property name of its own."""
    side = _side(line)
    cond = "yield" if S.COND_YIELD.search(line) else ("break" if S.COND_BREAK.search(line) else None)
    # Treat as a sub-row only when it leads with a direction or a secant marker
    lead = re.match(r"^\s*(?:\d+%\s*)?(?:secant|MD|TD)\b", line, re.I) or \
           re.match(r"^\s*(?:MD|TD)\s*:", line, re.I)
    if lead and (side or cond):
        return side, cond
    return None


def _resolve_subrow(section, cond):
    if section == "tensile":
        return "ts_yield" if cond == "yield" else ("ts_break" if cond == "break" else None)
    if section == "elongation":
        return "elongation"
    if section == "tear":
        return "tear"
    return None   # _ignore or unknown -> drop


def _set_or_merge(props, key, side, value, unit, method):
    if key in props:
        if side == "TD" and value is not None and "/" not in str(props[key]["value"]):
            props[key]["value"] = f'{props[key]["value"]}/{value}'
        return
    props[key] = {
        "label": S.PROP_LABEL[key],
        "method": method,
        "unit": unit,
        "value": value if value is not None else "",
    }


# ---------------------------------------------------------------------------
def extract(full_text, lines, filename):
    rec = {
        "source_file": os.path.basename(filename),
        "manufacturer": detect_manufacturer(full_text),
        "polymer": detect_polymer(full_text),
        "grade": detect_grade(full_text, filename),
        "properties": {},   # key -> {label, method, unit, value}
        "backend": "rule",
    }
    props = rec["properties"]
    pending = None          # (key) awaiting a value from a following line
    section = None          # current stacked-layout section family

    for i, line in enumerate(lines):
        # 1) section header? sets context for the bare sub-rows that follow.
        # A header carries no value of its own; a real property row always has a
        # number, so this never swallows single-line property rows.
        fam = _section_of(line)
        if fam is not None:
            hv, _ = _value_and_unit(line)
            if hv is None:
                section = fam
                pending = None
                continue

        key = _match_property(line)

        # 2) complete a wrapped value from the previous property line
        if key is None and pending is not None and _is_subrow(line) is None:
            val, unit = _value_and_unit(line)
            if val is not None:
                p = props[pending]
                p["value"] = val
                p["unit"] = p.get("unit") or unit
                p["method"] = p.get("method") or _extract_method(line)
                pending = None
            continue

        # 3) bare sub-row resolved by the current section (Dow stacked, tear)
        if key is None:
            sub = _is_subrow(line)
            if sub is not None and section is not None:
                side, cond = sub
                skey = _resolve_subrow(section, cond)
                if skey is None:            # _ignore section: drop the sub-row
                    continue
                val, unit = _value_and_unit(line)
                _set_or_merge(props, skey, side, val, unit,
                              _extract_method(line) or S.DEFAULT_METHOD.get(skey))
                continue
            continue

        # 4) a normal, self-describing property line
        pending = None
        section = None          # a full property name ends any stacked block
        side = _side(line)
        val, unit = _value_and_unit(line)
        method = _extract_method(line)

        if key in props:
            if side == "TD" and val is not None and "/" not in str(props[key]["value"]):
                props[key]["value"] = f'{props[key]["value"]}/{val}'
            continue

        props[key] = {
            "label": S.PROP_LABEL[key],
            "method": method,
            "unit": unit,
            "value": val if val is not None else "",
        }
        if val is None:
            pending = key

    _backfill_methods(props)
    _slip_and_stabilizer(full_text, props)
    _score(rec)
    return rec


def _backfill_methods(props):
    """Methods and a few units often sit on a line shared by two rows. Backfill
    the invariant standard value per property when the parser read none."""
    for key, p in props.items():
        if not p.get("method") and key in S.DEFAULT_METHOD:
            p["method"] = S.DEFAULT_METHOD[key]
        if not p.get("unit") and key in S.DEFAULT_UNIT:
            p["unit"] = S.DEFAULT_UNIT[key]


def _slip_and_stabilizer(full_text, props):
    t = full_text.lower()
    if re.search(r"(does\s*not\s*contain|without|no)\s*(any\s*)?slip", t) or \
       re.search(r"no\s*slip\s*&?\s*anti", t):
        slip = "NIL"
    elif re.search(r"(contains?|with|additivated\s*with)\s*slip|slip\s*(&|and)\s*anti", t):
        slip = "YES"
    else:
        slip = None
    if slip is not None:
        props["slip"] = {"label": "Slip/ Anti Block", "method": None, "unit": None, "value": slip}

    if "heat stabilizer" in t:
        m = re.search(r"heat\s*stabilizer\s*[:\-]?\s*(yes|no|nil)", t)
        props["heat_stab"] = {"label": "Heat Stabilizer", "method": None, "unit": None,
                              "value": (m.group(1).upper() if m else "YES")}


def _score(rec):
    conf = 1.0
    notes = []
    if not rec["manufacturer"]:
        conf -= 0.4; notes.append("manufacturer not identified")
    if not rec["grade"]:
        conf -= 0.3; notes.append("grade not identified")
    if not rec["polymer"]:
        conf -= 0.2; notes.append("polymer type not identified")
    numeric = sum(1 for p in rec["properties"].values()
                  if re.search(r"\d", str(p["value"])))
    if numeric < 4:
        conf -= 0.3; notes.append(f"only {numeric} numeric properties found")
    rec["confidence"] = round(max(conf, 0.0), 2)
    rec["needs_review"] = rec["confidence"] < 0.7 or not rec["manufacturer"] or not rec["grade"]
    rec["notes"] = "; ".join(notes)
