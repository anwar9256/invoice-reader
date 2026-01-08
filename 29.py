# Install Dependencies
# pip install -r requirements.txt

import base64
import json
import time
import zipfile
import re
from io import BytesIO
from pathlib import Path
from typing import List, Dict, Any
from fastapi import FastAPI, File, UploadFile, Request, HTTPException
from fastapi.responses import JSONResponse
import openai
from PIL import Image, ImageEnhance
from dotenv import load_dotenv
from deep_translator import GoogleTranslator
import os

# PDF → Image
try:
    from pdf2image import convert_from_bytes
except ImportError:
    convert_from_bytes = None

load_dotenv()

app = FastAPI(
    title="Kognitycs Invoice Reader (v4.2 - Multi-Page Support)",
    description="AI-powered Invoice Extraction | PDF (all pages) / Images / ZIP | Printed & Handwritten | Multi-language | Salesforce-ready JSON",
    version="4.2"
)

client = openai.OpenAI()

# Poppler path (set to None if installed globally)
POPPLER_PATH = r"poppler-25.07.0\Library\bin"
if not os.path.exists(POPPLER_PATH):
    print("Poppler not found locally → using system PATH (recommended)")
    POPPLER_PATH = None

# SUPPORTED FORMATS
ALLOWED_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg', '.webp', '.zip'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
CHUNK_SIZE = 1024 * 1024

# Confidence threshold for low-confidence fields
LOW_CONFIDENCE_THRESHOLD = 0.75

@app.middleware("http")
async def log_request(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration = (time.perf_counter() - start) * 1000
    print(f"Completed: {request.method} {request.url.path} → {duration:.1f}ms")
    return response


def translate_to_english(data: dict, detected_lang: str) -> tuple:
    if detected_lang.lower() in ['en', 'english', 'auto']:
        return data, detected_lang, None

    translator = GoogleTranslator(source='auto', target='en')
    translated = {}
    try:
        for k, v in data.items():
            if v is None:
                translated[k] = None
            elif isinstance(v, str) and v.strip():
                translated[k] = translator.translate(v)
            elif isinstance(v, list):
                translated[k] = [
                    {sk: translator.translate(sv) if isinstance(sv, str) and sv.strip() else sv
                     for sk, sv in item.items()} if isinstance(item, dict) else item
                    for item in v
                ]
            else:
                translated[k] = v
        return translated, detected_lang, "en"
    except Exception as e:
        print(f"Translation failed: {e}")
        return data, detected_lang, None


# Enhanced GPT-4o-mini prompt (same as before)
def extract_with_gpt_vision(image: Image.Image) -> tuple:
    start_time = time.perf_counter()
    
    try:
        # Pre-processing: sharpen + contrast
        image = image.convert("RGB")
        image = ImageEnhance.Sharpness(image).enhance(1.5)
        image = ImageEnhance.Contrast(image).enhance(1.3)
        
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=92, optimize=True)
        base64_image = base64.b64encode(buffer.getvalue()).decode('utf-8')
        
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": """
You are an expert invoice data extractor for Kognitycs Solutions. You handle printed, scanned, AND handwritten invoices in 100+ languages. 
Extract EXACTLY the following fields as structured JSON. Return ONLY valid JSON.

{
  "VendorName": "Supplier / Vendor name or null",
  "VendorAddress": "Full address or null",
  "VendorGST_TaxID": "GSTIN / VAT / TRN / Tax ID or null",
  "VendorEmail": "email or null",
  "VendorPhone": "phone or null",
  "InvoiceNumber": "invoice number or null",
  "InvoiceDate": "date (DD/MM/YYYY or any format) or null",
  "DueDate": "due date or null",
  "PurchaseOrderNumber": "PO number or null",
  "Currency": "currency code (INR, USD, EUR, etc.) or null",
  "Subtotal": "subtotal before tax as NUMBER or null",
  "Discount": "discount amount as NUMBER or null",
  "TaxType": "GST / VAT / Sales Tax / etc. or null",
  "TaxRate": "tax rate as NUMBER (e.g. 18.0) or null",
  "TaxAmount": "total tax amount as NUMBER or null",
  "GrandTotal": "final total amount as NUMBER or null",
  "PaymentTerms": "payment terms or null",
  "BankDetails": "bank account / IBAN / etc. or null",
  "Notes": "any remarks / notes or null",
  "DetectedLanguage": "ISO 639-1 code (en, hi, ta, de, fr, ...)",
  "ConfidenceScores": {
    "VendorName": 0.0-1.0,
    "InvoiceNumber": 0.0-1.0,
    "GrandTotal": 0.0-1.0,
    ...
  },
  "InvoiceItems": [
    {
      "LineNumber": 1,
      "Description": "item description",
      "Quantity": number or null,
      "UnitPrice": number or null,
      "TaxAmount": number or null,
      "LineTotal": number or null
    }
  ]
}

CRITICAL RULES:
1. Return ONLY valid JSON - NO markdown, NO explanation, NO ```json
2. Use confidence scores (0.0-1.0) for EVERY field (lower for handwriting)
3. Numbers as pure floats (12500.50) - NO symbols
4. Extract ALL line items (up to 100)
5. Preserve original text in Description (do NOT translate)
6. For handwritten invoices: allow lower confidence but extract if readable
7. Detect main language for DetectedLanguage
8. If field is missing → null, never guess
9. GrandTotal = most likely final amount (Total / Amount Due / Payable)
"""
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}},
                        {"type": "text", "text": "Extract invoice data precisely as specified."}
                    ]
                }
            ],
            max_tokens=4096,
            temperature=0.0,
            response_format={"type": "json_object"}
        )
        
        result = response.choices[0].message.content.strip()
        result = re.sub(r'^```json\s*|\s*```$', '', result, flags=re.IGNORECASE | re.MULTILINE)
        
        gpt_time = round((time.perf_counter() - start_time) * 1000, 2)
        parsed = json.loads(result)
        lang = parsed.get("DetectedLanguage", "en")
        
        return parsed, lang, gpt_time

    except Exception as e:
        gpt_time = round((time.perf_counter() - start_time) * 1000, 2)
        return {"error": f"GPT Vision failed: {str(e)}"}, "unknown", gpt_time


def pdf_to_images(content: bytes) -> List[Image.Image]:
    if not convert_from_bytes:
        raise Exception("pdf2image not installed. Run: pip install pdf2image")
    images = convert_from_bytes(content, dpi=300, poppler_path=POPPLER_PATH)
    if not images:
        raise Exception("PDF is empty")
    print(f"Success: PDF → {len(images)} pages")
    return images


def process_image(content: bytes) -> Image.Image:
    img = Image.open(BytesIO(content)).convert("RGB")
    if max(img.size) > 3000:
        ratio = 3000 / max(img.size)
        img = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS)
    print(f"Success: Image → {img.width}x{img.height}px")
    return img


def merge_invoice_data(pages_data: List[Dict]) -> Dict:
    """
    Combine data from multiple pages into one coherent invoice object.
    - Header fields: take the one with highest confidence or first non-null
    - Line items: concatenate from all pages
    """
    if not pages_data:
        return {"error": "No pages processed"}

    merged = {
        "VendorName": None,
        "VendorAddress": None,
        "VendorGST_TaxID": None,
        "VendorEmail": None,
        "VendorPhone": None,
        "InvoiceNumber": None,
        "InvoiceDate": None,
        "DueDate": None,
        "PurchaseOrderNumber": None,
        "Currency": None,
        "Subtotal": None,
        "Discount": None,
        "TaxType": None,
        "TaxRate": None,
        "TaxAmount": None,
        "GrandTotal": None,
        "PaymentTerms": None,
        "BankDetails": None,
        "Notes": None,
        "DetectedLanguage": "en",
        "ConfidenceScores": {},
        "InvoiceItems": [],
        "PageCount": len(pages_data)
    }

    # Track best confidence for header fields
    best_conf = {field: -1 for field in merged.keys() if field not in ["InvoiceItems", "PageCount", "DetectedLanguage"]}

    for page_data in pages_data:
        if "error" in page_data:
            continue

        # Update header fields if better confidence or missing
        for field in best_conf:
            if page_data.get(field) is not None:
                conf = page_data["ConfidenceScores"].get(field, 0)
                if conf > best_conf[field]:
                    merged[field] = page_data[field]
                    merged["ConfidenceScores"][field] = conf
                    best_conf[field] = conf

        # Append line items with page reference
        for item in page_data.get("InvoiceItems", []):
            item_with_page = item.copy()
            item_with_page["Page"] = page_data.get("page", 1)
            merged["InvoiceItems"].append(item_with_page)

        # Update detected language (prefer non-English if mixed)
        lang = page_data.get("DetectedLanguage", "en")
        if lang != "en" and merged["DetectedLanguage"] == "en":
            merged["DetectedLanguage"] = lang

    # Recalculate totals if needed (optional)
    if merged["GrandTotal"] is None and merged["InvoiceItems"]:
        grand_total = sum(item.get("LineTotal", 0) for item in merged["InvoiceItems"])
        merged["GrandTotal"] = grand_total
        merged["ConfidenceScores"]["GrandTotal"] = 0.85  # heuristic

    return merged


async def process_zip(content: bytes):
    results = []
    with zipfile.ZipFile(BytesIO(content)) as z:
        for info in z.infolist():
            if info.is_dir() or info.filename.startswith("__MACOSX"):
                continue
            if Path(info.filename).suffix.lower() in ALLOWED_EXTENSIONS:
                data = z.read(info.filename)
                result = await process_file(data, info.filename)
                results.append({"file": info.filename, "result": result})
    return results


def add_error_feedback(data: dict) -> dict:
    errors = []
    if not data.get("VendorName"):
        errors.append("Vendor name could not be extracted.")
    if not data.get("InvoiceNumber"):
        errors.append("Invoice number could not be extracted.")
    if not data.get("GrandTotal"):
        errors.append("Total amount could not be extracted.")
    
    data["warnings"] = errors
    data["needs_review"] = bool(errors)
    return data


async def process_file(content: bytes, filename: str) -> dict:
    ext = Path(filename).suffix.lower()
    timing = {}

    try:
        if ext == ".pdf":
            t0 = time.perf_counter()
            images = pdf_to_images(content)
            timing["pdf_to_image_ms"] = round((time.perf_counter() - t0) * 1000, 2)

            pages_data = []
            for i, img in enumerate(images, 1):
                data, lang, gpt_ms = extract_with_gpt_vision(img)
                data["page"] = i
                pages_data.append(data)
                timing[f"gpt_page_{i}_ms"] = gpt_ms

            # Merge all pages
            merged_data = merge_invoice_data(pages_data)
            timing["total_gpt_ms"] = sum(timing.get(f"gpt_page_{i}_ms", 0) for i in range(1, len(images)+1))

        elif ext in {".jpg", ".jpeg", ".png", ".webp"}:
            t0 = time.perf_counter()
            image = process_image(content)
            timing["image_processing_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            data, lang, gpt_ms = extract_with_gpt_vision(image)
            data["page"] = 1
            merged_data = merge_invoice_data([data])
            timing["gpt_vision_ms"] = gpt_ms

        else:
            return {"error": "Unsupported format"}

        if "error" in merged_data:
            return merged_data

        # Add feedback & review flag
        merged_data = add_error_feedback(merged_data)

        # Translation
        translated, orig_lang, to_lang = translate_to_english(merged_data, merged_data.get("DetectedLanguage", "en"))

        result = {
            "filename": filename,
            "extracted_data": merged_data,
            "language": {"detected": orig_lang, "translated_to": to_lang},
            "timing": timing,
            "is_handwritten": any(score < LOW_CONFIDENCE_THRESHOLD for score in merged_data.get("ConfidenceScores", {}).values())
        }
        if to_lang:
            result["translated_data"] = translated

        return result

    except Exception as e:
        return {"error": str(e), "needs_review": True}


@app.post("/extract")
async def extract(file: UploadFile = File(...)):
    start = time.perf_counter()
    filename = file.filename or "unknown"
    ext = Path(filename).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, detail=f"Only {', '.join(sorted(ALLOWED_EXTENSIONS))} allowed")

    content = b""
    while chunk := await file.read(CHUNK_SIZE):
        content += chunk
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(413, detail="File too large (max 10MB)")

    timing = {
        "file_size_mb": round(len(content) / (1024**2), 2),
        "read_ms": round((time.perf_counter() - start) * 1000, 2)
    }

    if ext == ".zip":
        results = await process_zip(content)
        return {
            "status": "success",
            "type": "zip",
            "files_processed": len(results),
            "results": results,
            "timing": {**timing, "total_ms": round((time.perf_counter() - start) * 1000, 2)}
        }

    result = await process_file(content, filename)
    result["timing"] = {**timing, "total_ms": round((time.perf_counter() - start) * 1000, 2)}
    result["status"] = "success" if "error" not in result else "error"

    return JSONResponse(result)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=1234)