# TDS Extractor

Vendor-agnostic extractor for polyethylene (PE) film grade datasheets. Drop PDF
datasheets into a folder, run one command, and the tool reads each sheet and
populates an Excel workbook in the same long/tidy layout as the master
`Polymer_Data_sheet.xlsx`.

Built and verified against eight real datasheets across very different
layouts: six Indian LLDPE blown-film grades (Reliance, GAIL, Haldia,
HMEL/Polysure, IOCL, OPAL) plus two international sheets with different
conventions (Dow ELITE, dual English/SI columns and stacked MD/TD tensile
rows; SABIC 118LJ, "stress at break, MD" style rows and kg/m3 density).
Designed to take any similar PE film datasheet without per-vendor code
changes.

## What it does

1. Reads every PDF in an input folder.
2. Detects manufacturer, polymer family (LLDPE / LDPE / HDPE / mLLDPE), and grade.
3. Extracts the standard property set: MFI, density, tensile strength at yield
   and break (MD/TD), elongation at break, dart impact, tear strength, haze,
   gloss, COF, slip / anti-block, heat stabilizer.
4. Writes one row per property into the matching per-polymer sheet, preserving
   the vendor's native units (no unit conversion).
5. Tags every grade with a confidence score and a needs-review flag, plus the
   source file and which backend produced the row.

## Native units, no conversion

The master sheet keeps each vendor's reported units as-is. GAIL reports tensile
in kg/cm2, Reliance in MPa, SABIC density in kg/m3, and the tool does not
normalise them. It normalises property *names* only, never the *values* or
*units*. This keeps the output faithful to the source and avoids silent
rounding errors feeding into material decisions.

One deliberate exception: when a sheet prints English and SI columns side by
side (Dow style, e.g. "1720 psi 11.9 MPa"), the tool keeps the SI value, since
that is what a metric shop works in. It still does not convert: it picks the
metric column the vendor already printed.

## Two backends, one interface

1. **RuleExtractor** (default): deterministic. Uses `pdfplumber` plus a synonym
   registry. Offline, free, CPU-only, no API key. Handles the known layouts.
2. **LLMExtractor** (fallback): provider-agnostic. Hands the datasheet text to
   an LLM with a strict JSON schema. Same output record shape. The provider is
   interchangeable: Anthropic (Claude), OpenAI, Google Gemini, or any
   OpenAI-compatible endpoint (OpenRouter, Together, Groq, Azure, a local
   vLLM/Ollama server). You supply provider + API token + model. All calls go
   over plain HTTPS, so no provider SDK is required.


## Install

```
pip install -r requirements.txt
```

`pdfplumber` and `openpyxl` are required. `anthropic` is optional (only needed
for the LLM fallback). `streamlit` is optional (only for the review UI).

## Usage

Batch CLI:

```
python -m tds_extractor.cli --in path/to/pdf_folder --out output.xlsx
```

Append into an existing master workbook (skips grades already present, by
manufacturer + grade):

```
python -m tds_extractor.cli --in path/to/pdf_folder --out master.xlsx --template master.xlsx
```

Flags:

- `--no-llm`     force rules-only even if an API key is set
- `--no-dedupe`  write every extracted grade even if it already exists

Convenience wrapper (same as the CLI with sane defaults):

```
python run.py --in path/to/pdf_folder --out output.xlsx
```

## Run with Docker (server deployment)

CPU-only, no GPU. Comfortable on a small box (tested target: 4-core i3, 16 GB).

One-command serve with compose:

```
docker compose up -d --build
```

Then open `http://<server-ip>:8501`. Put datasheet PDFs in `./data/in` on the
host (mounted to `/data/in`); written workbooks land in `./data/out`. In the UI
the folder path defaults to `/data/in`, so the drop-a-folder workflow works
against the mounted directory.

Optional LLM fallback: set the provider and token in the environment before
bringing the stack up (or paste a token in the UI per run). Leave them unset to
stay fully offline.

```
TDS_LLM_PROVIDER=openai TDS_LLM_API_KEY=sk-... docker compose up -d
```

Plain Docker without compose:

```
docker build -t tds-extractor .
docker run -d --name tds-extractor -p 8501:8501 \
  -e TDS_INPUT_DIR=/data/in \
  -v /host/path/pdfs:/data/in \
  -v /host/path/out:/data/out \
  tds-extractor
```

Run the batch CLI inside the same image (no UI):

```
docker run --rm \
  -v /host/path/pdfs:/data/in \
  -v /host/path/out:/data/out \
  tds-extractor \
  python -m tds_extractor.cli --in /data/in --out /data/out/result.xlsx
```

Health: the container exposes Streamlit's check at `/_stcore/health`, wired into
Docker's HEALTHCHECK. The compose file caps the container at 3 CPUs / 4 GB,
which is ample; adjust in `docker-compose.yml` if you want.
## Review UI (optional)

```
streamlit run app.py
```

Lets you point at a folder (or upload PDFs), run extraction, see each grade's
confidence, edit any value inline before writing, and export the workbook.
Useful for the needs-review rows. The sidebar has the LLM fallback controls:
pick a provider, paste your token, optionally set a model or base URL.

## Output layout

Per-polymer sheets (LLDPE, LDPE, HDPE, mLLDPE). Columns A-G:

```
S.NO | MANUFACTURER | GRADE | PROPERTY | TEST METHOD | UNIT | VALUE
```

S.NO, MANUFACTURER, GRADE are filled only on each grade's first row, matching
the master. Audit columns I-L on the first row carry CONFIDENCE, NEEDS_REVIEW,
SOURCE_FILE, BACKEND. Rows needing review are filled amber.

## Adding a new vendor

If a new datasheet extracts cleanly, nothing to do. If a value comes out wrong
or empty:

1. Add the vendor keyword to `MANUFACTURERS` in `schema.py`.
2. Add any new property phrasing as a synonym regex in `PROPERTIES`.

No other file needs editing. The LLM fallback covers the gap in the meantime.

## Files

- `schema.py`         all vendor-specific config (properties, units, methods, manufacturers)
- `pdf_reader.py`     PDF text + line extraction
- `rule_extractor.py` deterministic extractor
- `llm_extractor.py`  Claude API fallback
- `router.py`         picks backend per file
- `excel_writer.py`   writes the long-format workbook
- `cli.py`            command-line entry
- `app.py`            Streamlit review UI
- `run.py`            convenience wrapper
- `Dockerfile`        container image (serves the UI on 8501)
- `docker-compose.yml` one-command serve with mounted in/out folders
- `.streamlit/config.toml` headless server settings


## Exporting the Excel Workbook

There are two ways to retrieve the extracted Excel data depending on whether you prefer a quick browser download or a server-side file generation.

### Method 1: Direct Browser Download (Simplest)

This is the easiest path and requires no server or SSH access.

1. After the extraction completes in the web UI, click the **Write workbook** button.
2. Click the **Download workbook** button that appears.
3. The `.xlsx` file will download directly to your local device via your browser.

---

### Method 2: Server-Side Generation via CLI

If you prefer the file to land directly on the server's disk, you can bypass the UI's temporary download flow and use the batch CLI instead.

The container is configured with a persistent volume mount. Anything written to `/data/out` inside the container automatically appears at `~/Polymer/tds_tool/data/out` on the host machine.

#### 1. Run the Extraction CLI

Execute the following command to run the extractor inside the container and save the output directly to the shared volume:

```bash
sudo docker compose exec tds-extractor \
  python -m tds_extractor.cli --in /data/in --out /data/out/result.xlsx

```

#### 2. Download the File Locally (Optional)

Once the command finishes, the file will be sitting on your server at `~/Polymer/tds_tool/data/out/result.xlsx`. You can pull it down to your local machine using `scp`:

```bash
scp loss_maximiser@192.168.70.3:~/Polymer/tds_tool/data/out/result.xlsx .

```
