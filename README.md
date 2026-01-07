# pdf-masker (Qt)

Local desktop UI (Qt/PySide6) to select a PDF and write a **redacted** (masked) PDF next to it.

## Current Implementation

### PII Detection

- **Model**: `nvidia/gliner-PII` (GLiNER-based)
- **Detection Labels**: name, first_name, last_name, address, zip_code, city, state, country, email, phone_number, credit_card, ssn, date_of_birth, passport_number, driver_license_number, medical_record_number, vehicle_registration_number, ip_address, mac_address, biometric_data, account_number, user_name, password
- **Threshold**: Configurable via UI or environment variable (default: 0.5)

### Redaction

- **Method**: PyMuPDF redaction annotations + `apply_redactions()` (secure removal)
- **Modes**:
  - **Black**: Black boxes over detected PII
  - **Label**: Shows PII type labels (e.g., "[email]", "[name]")
- **Metadata**: Optional stripping of document metadata (author, creator, etc.)

### Features

- **Single File Mode**: Process one PDF file at a time
- **Directory Mode**: Batch process entire directories with recursive PDF discovery
- **Progress Tracking**: Real-time progress with cancellation support
- **Model Caching**: LRU cache for model loading (first run downloads model)

## Run (Nix)

```bash
nix run .
```

## Dev shell

```bash
nix develop
python -m pdf_masker.gui
```

## Environment variables

- `PII_MODEL` (default: `nvidia/gliner-PII`)
- `PII_SCORE_THRESHOLD` (default: `0.5`) - Model score threshold (0.0-1.0)
- `HF_HOME` - Hugging Face cache directory

Example:

```bash
export HF_HOME="$PWD/.cache/hf"
export PII_SCORE_THRESHOLD=0.3
nix run .
```

## Usage

1. **Launch the application** via `nix run .` or `python -m pdf_masker.gui`
2. **Select Process Mode**: Single File or Directory
3. **Choose Input**: Select PDF file(s) or input directory
4. **Choose Output**: Specify output location
5. **Configure Options**:
   - **Mode**: Black (black boxes) or Label (show PII type)
   - **Threshold**: Higher values = fewer matches (0-100%)
   - **Strip Metadata**: Remove document metadata
6. **Click "Mask PDF"** or "Mask All PDFs" to process

## Notes / Limitations

- Works best for "digital PDFs" that contain selectable text
- Scanned/image-only PDFs need OCR before entity detection & redaction
- Matching is done by searching for detected entity strings on each page; hyphenation/line breaks can reduce hit-rate
- First run downloads the GLiNER model (~100MB) and may take time
- Processing time depends on PDF size and number of pages
- Model performance varies by language and PII type complexity
