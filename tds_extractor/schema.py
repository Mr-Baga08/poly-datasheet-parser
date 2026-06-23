"""Canonical schema for polymer technical datasheet extraction.

Everything vendor-specific lives here. To support a new property, synonym,
unit, or manufacturer, edit this file only. No parser code changes needed.
"""
import re

# --- Canonical properties --------------------------------------------------
# key -> (display label used in the Excel, list of synonym regexes)
# Order matters: the parser tests properties top to bottom and a line is
# assigned to the FIRST property whose synonym matches. Put the more specific
# patterns above the more general ones.
PROPERTIES = [
    ("mfi",        "MFI",                                   [r"melt\s*flow\s*(index|rate)", r"melt\s*index", r"\bMFI\b", r"\bMFR\b"]),
    ("density",    "Density",                               [r"\bdensity\b"]),
    ("ts_yield",   "Tensile Strength at Yield (MD/TD)",     [r"tensile\s*strength.*yield", r"stress\s*at\s*yield"]),
    ("ts_break",   "Tensile Strength at Break (MD/TD)",     [r"ultimate\s*tensile\s*strength", r"tensile\s*(elongation\s*)?strength.*break", r"stress\s*at\s*break"]),
    ("elongation", "Elongation at Break (MD/TD)",           [r"strain\s*at\s*break", r"elongation"]),
    ("dart",       "Dart Impact (38 mm dart, 66 cm height)",[r"dart\s*(?:drop\s*)?impact"]),
    ("tear",       "Tear Strength (MD/TD)",                 [r"elmendorf", r"tear\s*strength"]),
    ("haze",       "Haze",                                  [r"\bhaze\b"]),
    ("gloss",      "Gloss",                                 [r"\bgloss\b"]),
    ("cof",        "COF (static/dynamic)",                  [r"coefficient\s*of\s*friction", r"\bCOF\b"]),
    ("melt_temp",  "DSC Melting Temperature",               [r"dsc\s*melting", r"melting\s*temperature"]),
]

PROP_LABEL = {k: lbl for k, lbl, _ in PROPERTIES}
PROP_SYNONYMS = {k: [re.compile(p, re.I) for p in pats] for k, _, pats in PROPERTIES}

# Properties whose value is naturally MD/TD (a pair). Used for confidence checks.
PAIR_PROPS = {"ts_yield", "ts_break", "elongation", "tear", "cof"}

# --- Units -----------------------------------------------------------------
# Longest-first so "g/10 min" wins over "g".  Matched case-insensitively.
UNIT_VOCAB = [
    "g/10 min", "g/10min", "gm/10 min", "gm/10min",
    "kg/cm2", "kg/cm²", "kg/m³", "kg/m3", "gm/cm3", "gm/cm³", "g/cm3", "g/cm³", "g/cc",
    "g/micron", "g/mic", "g/µm", "g/um", "g/µ", "g/μ",
    "J/cm3", "J/cm³", "J/mm", "psi",
    "MPa", "GU", "%", "°C", "g", "-",
]
UNIT_RE = re.compile(r"(?<![A-Za-z])(" + "|".join(re.escape(u) for u in UNIT_VOCAB) + r")(?![A-Za-z])", re.I)

# Canonicalise unicode/casing noise in units (keeps the vendor's intent).
UNIT_CANON = {
    "g/10min": "g/10 min", "gm/10min": "g/10 min", "gm/10 min": "g/10 min",
    "gm/cm3": "g/cc", "gm/cm³": "g/cc", "g/cm3": "g/cc", "g/cm³": "g/cc",
    "g/mic": "g/µm", "g/micron": "g/µm", "g/um": "g/µm", "g/µ": "g/µm", "g/μ": "g/µm",
    "kg/cm²": "kg/cm2", "kg/m3": "kg/m³", "j/cm3": "J/cm³", "j/cm³": "J/cm³",
}

# SI units preferred when a sheet reports English + SI side by side (Dow style).
SI_UNITS = {"mpa", "g/cm3", "g/cm³", "g/cc", "kg/m³", "kg/m3", "%", "g/µm", "°c",
            "j/cm³", "j/cm3", "j/mm", "g"}
ENG_UNIT_RE = re.compile(r"(?<![A-Za-z])(psi|lbf|°F|in·lb|ft·lb|ft·lb/in3|mil)(?![A-Za-z])", re.I)

ASTM_RE = re.compile(r"\bASTM\s*D?\s*\d{3,4}[A-Z]?\b", re.I)
# value: single number or MD/TD pair, optional comparator, optional spaces around /
VALUE_RE = re.compile(r"([<>]?\s*\d+(?:\.\d+)?(?:\s*/\s*[<>]?\d+(?:\.\d+)?)?)")

# --- Manufacturer detection (brand / legal-name keywords) ------------------
MANUFACTURERS = [
    ("RELIANCE", [r"\breliance\b", r"\bRIL\b", r"relene", r"repol", r"\bril\.com"]),
    ("GAIL",     [r"\bGAIL\b", r"g-?lene", r"gailonline"]),
    ("HALDIA",   [r"haldia", r"halene", r"\bHPL\b", r"haldiapetrochemicals"]),
    ("HMEL",     [r"\bHMEL\b", r"polysure", r"hpcl-?mittal", r"\bhmel\.in"]),
    ("IOCL",     [r"\bIOCL\b", r"indian\s*oil", r"\bpropel\b", r"sclairtech", r"propel\.indianoil"]),
    ("OPAL",     [r"\bOPAL\b", r"opalene", r"ongc\s*petro", r"opalindia"]),
    ("DOW",      [r"\bdow\b", r"\bELITE\b", r"dowlex", r"insite", r"dow\s*chemical"]),
    ("SABIC",    [r"\bSABIC\b", r"sabic\.com"]),
    ("EXXONMOBIL", [r"exxon\s*mobil", r"\bexxonmobil\b", r"\bExceed\b", r"\bEnable\b", r"\bLLDPE\s*LL\b"]),
    ("LYONDELLBASELL", [r"lyondell\s*basell", r"lyondellbasell", r"\bbasell\b", r"\bPetrothene\b", r"\bLupolen\b"]),
    ("BOREALIS", [r"\bborealis\b", r"\bborstar\b"]),
    ("BOROUGE",  [r"\bborouge\b"]),
]
MANUFACTURERS = [(n, [re.compile(p, re.I) for p in pats]) for n, pats in MANUFACTURERS]

# --- Polymer type detection -> target Excel sheet --------------------------
POLYMER_RULES = [
    ("mLLDPE", [r"metallocene", r"\bmLLDPE\b", r"\bm-?lldpe\b"]),
    ("LLDPE",  [r"linear\s*low[\s-]*density", r"\bLLDPE\b"]),
    ("HDPE",   [r"high[\s-]*density", r"\bHDPE\b"]),
    ("LDPE",   [r"low[\s-]*density", r"\bLDPE\b"]),   # only reached if not linear/high
]
POLYMER_RULES = [(n, [re.compile(p, re.I) for p in pats]) for n, pats in POLYMER_RULES]

# --- Section headers for stacked layouts (Dow, SABIC) ----------------------
# A line matching this is a product title / description, not a data row.
POLYMER_TITLE = re.compile(r"(linear\s*low|high|low)[\s-]*density\s*poly", re.I)

# Some sheets put a property family on a header line, then split the actual
# values across indented sub-rows (MD/TD, Yield/Break). The header sets a
# context that the sub-rows inherit.
SECTION_HEADERS = [
    ("tensile",     [re.compile(r"^\s*tensile\s*strength\b", re.I),
                     re.compile(r"^\s*tensile\s*properties\b", re.I)]),
    ("elongation",  [re.compile(r"^\s*tensile\s*elongation\b", re.I)]),
    ("tear",        [re.compile(r"^\s*elmendorf", re.I),
                     re.compile(r"^\s*tear\s*strength\b", re.I)]),
    # ignored families: their header sets context so stray sub-rows are skipped
    ("_ignore",     [re.compile(r"^\s*secant\s*modulus\b", re.I),
                     re.compile(r"^\s*film\s*toughness\b", re.I),
                     re.compile(r"^\s*puncture\b", re.I)]),
]

# A bare sub-row: a direction (MD/TD), optional condition (Yield/Break), value.
SUBROW_RE = re.compile(r"^\s*(?:(MD|TD)\s*:?\s*)?(yield|break)?\b", re.I)
COND_YIELD = re.compile(r"yield", re.I)
COND_BREAK = re.compile(r"break", re.I)

# Standard ASTM method per property (invariant across vendors). Used only to
# backfill when the sheet puts the method on a shared adjacent line.
DEFAULT_METHOD = {
    "mfi": "ASTM D1238", "ts_yield": "ASTM D882", "ts_break": "ASTM D882",
    "elongation": "ASTM D882", "tear": "ASTM D1922", "dart": "ASTM D1709A",
    "haze": "ASTM D1003", "gloss": "ASTM D2457", "cof": "ASTM D1894",
}

# Units that are invariant across vendors (backfill only when on a shared line).
DEFAULT_UNIT = {"mfi": "g/10 min", "elongation": "%", "haze": "%", "dart": "g/µm"}

# Grade code: e.g. JF18010, F18S010U, 71602S, F0118L, 020F18A, F2001S
GRADE_RE = re.compile(r"\b(?=[A-Z0-9]*\d)[A-Z0-9]{4,10}\b")
GRADE_STOPWORDS = {"LLDPE", "LDPE", "HDPE", "ASTM", "D1238", "D1505", "D882",
                   "D1709", "D1922", "D1003", "D2457", "D792", "D523", "D3418",
                   "D1894", "UNIPOLTM", "UNIPOL", "MD", "TD", "BUR", "PWM", "MSDS",
                   "FDA", "CFR", "TDS"}
