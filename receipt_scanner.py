import os
import time
import json
import re
import shutil
import gspread
import pypdfium2 as pdfium
import google.generativeai as genai
import PIL.Image
from google.oauth2.service_account import Credentials

# --- 1. SETUP ---
scopes = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
creds = Credentials.from_service_account_file("credentials.json", scopes=scopes)
client = gspread.authorize(creds)
sheet = client.open("Robocon Claims").sheet1

genai.configure(api_key=os.environ.get("GEMINI_API_KEY", ""))
model = genai.GenerativeModel('gemini-2.5-flash-lite')

folder_path = "receipts"
processed_dir = os.path.join(folder_path, "processed")
failed_dir = os.path.join(folder_path, "failed")
for d in [processed_dir, failed_dir]:
    if not os.path.exists(d): os.makedirs(d)

# --- 2. PASS 1: DETECT RECEIPT BOUNDARIES ---
def detect_receipt_boundaries(all_pages, filename):
    print(f"   🔍 Detecting receipt boundaries in {len(all_pages)} pages...")

    boundary_prompt = """
Look at these document pages. Your ONLY task is to identify where each receipt starts.
A receipt always begins with a BANK TRANSACTION page (shows amount paid, date, merchant name).

Return ONLY a JSON array of start page numbers (1-indexed).
Example: if receipts start at page 1, 4, and 9 → return [1, 4, 9]

Return ONLY the JSON array. No explanation, no markdown, no backticks.
"""

    try:
        response = model.generate_content([boundary_prompt] + all_pages)
        match = re.search(r'\[.*?\]', response.text, re.DOTALL)
        if match:
            boundaries = json.loads(match.group(0))
            print(f"   📍 Found {len(boundaries)} receipt(s) starting at pages: {boundaries}")
            return boundaries
    except Exception as e:
        print(f"   ⚠️  Boundary detection failed: {e}")

    return None

# --- 3. PASS 2: EXTRACT DATA FROM EACH RECEIPT GROUP ---
def process_receipt_data(content_list, label):
    print(f"   🧐 Extracting: {label}...")

    prompt = """
You are a receipt data extraction assistant. You will receive pages belonging to ONE or MORE receipts.

## HOW TO IDENTIFY ONE RECEIPT
- A receipt typically spans 2 to 4 pages.
- Page 1: Bank transaction invoice (contains final amount paid, date, merchant).
- Page 2 onwards: Order details (contains item names, item IDs/SKUs).
- A new receipt starts when you see a new bank transaction page.

## EXTRACTION RULES

1. "date": Transaction date from the BANK page in DD/MM/YYYY format.

2. "barang": List ALL items from the ORDER pages for this receipt.
   Format each item as: [ITEM_ID] Item Full Name + Specs
   Separate each item with a NEWLINE (\\n).
   - Every item MUST have an item ID. If not found, use [-].
   - Do NOT mix items from different receipts.

3. "pembekal": Merchant name in UPPERCASE from the bank page (e.g., SHOPEE, TAOBAO.COM, LAZADA).

4. "no_resit": Order ID from the ORDER pages only.
   - NOT the bank reference or transaction number.
   - If multiple, separate with NEWLINE (\\n).

5. "harga": Final amount deducted from bank, numbers only (e.g., 22.21).
   - Use the bank-deducted total, NOT item subtotals.

## OUTPUT FORMAT
Always return a JSON array, even for a single receipt:
[
  {"date": "...", "barang": "...", "pembekal": "...", "no_resit": "...", "harga": "..."}
]

Return ONLY the JSON array. No explanation, no markdown, no backticks.
"""

    try:
        response = model.generate_content([prompt] + content_list)
        match = re.search(r'\[.*\]', response.text, re.DOTALL)

        if match:
            receipts = json.loads(match.group(0))
            if not isinstance(receipts, list):
                receipts = [receipts]

            print(f"      📋 Found {len(receipts)} receipt(s)")
            saved = 0

            for i, data in enumerate(receipts):
                clean_price = re.sub(r'[^\d.]', '', str(data.get('harga', '0')))

                if not clean_price or float(clean_price or 0) == 0:
                    print(f"      ⚠️  Receipt {i+1}: Price missing or zero, skipping.")
                    continue

                row = [
                    data.get('date', ''),
                    data.get('barang', '').strip(),
                    data.get('pembekal', '').upper(),
                    data.get('no_resit', '').strip(),
                    clean_price
                ]

                sheet.append_row(row, value_input_option='USER_ENTERED')
                print(f"      ✅ Saved — {data.get('pembekal','').upper()} | RM {clean_price}")
                saved += 1

            return saved

        else:
            print(f"      ❌ AI failed to return valid JSON for {label}")
            return 0

    except json.JSONDecodeError as e:
        print(f"      🚨 JSON parse error for {label}: {e}")
        return 0
    except Exception as e:
        print(f"      🚨 Error processing {label}: {e}")
        return 0

# --- 4. MAIN BATCH LOOP ---
def run_scanner():
    print("🚀 Starting Robocon Receipt Scanner...")

    files = [f for f in os.listdir(folder_path)
             if not f.startswith('.') and not os.path.isdir(os.path.join(folder_path, f))]

    if not files:
        print("📂 No files found in receipts folder.")
        return

    print(f"📂 Found {len(files)} file(s) to process.\n")
    summary = {"files": 0, "receipts": 0, "total_rm": 0.0, "failed": []}

    for filename in files:
        path = os.path.join(folder_path, filename)
        summary["files"] += 1
        print(f"{'='*50}")
        print(f"📄 Processing: {filename}")

        try:
            all_pages = []

            # --- Load file ---
            if filename.lower().endswith('.pdf'):
                pdf = pdfium.PdfDocument(path)
                for i in range(len(pdf)):
                    img = pdf[i].render(scale=0.8).to_pil()
                    img.thumbnail((1000, 1400))
                    all_pages.append(img)
                pdf.close()
                print(f"   📑 {len(all_pages)} pages loaded")

            elif filename.lower().endswith(('.png', '.jpg', '.jpeg', '.webp')):
                img = PIL.Image.open(path)
                img.thumbnail((1000, 1400))
                all_pages.append(img.copy())
                img.close()
                print(f"   🖼️  Image loaded")

            else:
                print(f"   ⚠️  Unsupported file type, skipping.")
                continue

            if not all_pages:
                continue

            all_success = True

            # --- PDF: two-pass (boundary detect → per-receipt extract) ---
            if filename.lower().endswith('.pdf') and len(all_pages) > 3:

                boundaries = detect_receipt_boundaries(all_pages, filename)
                time.sleep(4)

                if boundaries:
                    receipt_groups = []
                    for idx, start in enumerate(boundaries):
                        end = boundaries[idx + 1] if idx + 1 < len(boundaries) else len(all_pages) + 1
                        group = all_pages[start - 1: end - 1]
                        receipt_groups.append((start, end - 1, group))
                        print(f"   📎 Receipt {idx+1}: pages {start}–{end-1}")
                else:
                    # Fallback: safe 4-page chunks
                    print(f"   ⚠️  Falling back to 4-page chunks")
                    receipt_groups = [
                        (i+1, min(i+4, len(all_pages)), all_pages[i:i+4])
                        for i in range(0, len(all_pages), 4)
                    ]

                for idx, (start, end, group) in enumerate(receipt_groups):
                    label = f"{filename} | receipt {idx+1} (pages {start}–{end})"
                    count = process_receipt_data(group, label)
                    summary["receipts"] += count
                    if count == 0:
                        all_success = False
                    time.sleep(4)

            # --- Single image or small PDF: direct extract ---
            else:
                count = process_receipt_data(all_pages, filename)
                summary["receipts"] += count
                if count == 0:
                    all_success = False
                time.sleep(4)

            # Close all images
            for img in all_pages:
                if hasattr(img, 'close'): img.close()

            # Move file based on result
            if all_success:
                shutil.move(path, os.path.join(processed_dir, filename))
                print(f"   📁 Moved to: processed/")
            else:
                shutil.move(path, os.path.join(failed_dir, filename))
                print(f"   ⚠️  Partial failure — moved to: failed/")
                summary["failed"].append(filename)

        except Exception as e:
            print(f"   🚨 Fatal error on {filename}: {e}")
            summary["failed"].append(filename)
            try:
                shutil.move(path, os.path.join(failed_dir, filename))
            except:
                pass

    # --- Summary ---
    print(f"\n{'='*50}")
    print(f"🎉 All done!")
    print(f"📊 {summary['files']} file(s) processed → {summary['receipts']} receipt(s) saved to Google Sheets")
    if summary["failed"]:
        print(f"⚠️  {len(summary['failed'])} failed file(s): {', '.join(summary['failed'])}")
        print(f"   → Check the receipts/failed/ folder")

if __name__ == "__main__":
    run_scanner()
