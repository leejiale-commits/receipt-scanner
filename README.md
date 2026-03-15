# Robocon Receipt Scanner

Automated receipt scanner that extracts data from PDF/image receipts using Google Gemini AI and saves to Google Sheets.

## What it does
- Scans PDF and image receipts from a folder
- Detects multiple receipts within a single PDF automatically
- Extracts date, items (with item IDs), merchant, order number, and amount
- Saves each receipt as one row in Google Sheets
- Moves processed files to `receipts/processed/` and failed files to `receipts/failed/`

## Setup

### 1. Clone the repo
```bash
git clone https://github.com/YourUsername/robocon-receipt-scanner.git
cd robocon-receipt-scanner
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Set up Google Sheets API
- Go to [Google Cloud Console](https://console.cloud.google.com)
- Create a project → Enable Google Sheets API and Google Drive API
- Create a Service Account → Download `credentials.json`
- Place `credentials.json` in the project root folder
- Share your Google Sheet with the service account email

### 4. Set up Gemini API
- Go to [Google AI Studio](https://aistudio.google.com)
- Get your API key
- Set it as an environment variable:

**Windows:**
```bash
set GEMINI_API_KEY=your_api_key_here
```

**Mac/Linux:**
```bash
export GEMINI_API_KEY=your_api_key_here
```

### 5. Prepare your receipts folder
```
robocon-receipt-scanner/
├── receipt_scanner.py
├── credentials.json        ← your credentials (not uploaded to GitHub)
└── receipts/               ← drop your receipt files here
    ├── january.pdf
    └── shopee_order.png
```

## Usage
```bash
python receipt_scanner.py
```

## Google Sheet columns
| No | Date | Barang | Pembekal | No Resit | Harga |
|---|---|---|---|---|---|
| 1 | 02/01/2026 | [SKU123] Item name | SHOPEE | 12345678 | 22.50 |

## Supported file types
- PDF (multi-receipt supported)
- PNG, JPG, JPEG, WEBP

## Notes
- Uses `gemini-2.5-flash-lite` model (free tier)
- PDF receipts are processed using a two-pass approach: boundary detection first, then extraction per receipt
- `credentials.json` and `receipts/` folder are excluded from GitHub for privacy
