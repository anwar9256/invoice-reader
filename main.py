# Install Dependencies
# pip install -r requirements.txt

import base64
import json
import time
import zipfile
import re
from io import BytesIO
from pathlib import Path
from fastapi import FastAPI, File, UploadFile, Request
from fastapi.responses import JSONResponse
import openai
from PIL import Image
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
    title="Invoice Extractor",
    description="PDF • JPG • PNG • WebP • ZIP | 100+ Languages | 200+ Label Variations | GPT-4o Vision",
    version="5.0"
)

client = openai.OpenAI()

# Poppler (set to None if installed globally)
POPPLER_PATH = r"poppler-25.07.0\Library\bin"
if not os.path.exists(POPPLER_PATH):
    print("Poppler not found locally → using system PATH (recommended)")
    POPPLER_PATH = None

# SUPPORTED FORMATS
ALLOWED_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg', '.webp', '.zip'}
MAX_FILE_SIZE = 2 * 1024 * 1024 * 1024  # 2GB
CHUNK_SIZE = 1024 * 1024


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


# YOUR ORIGINAL ULTIMATE GPT VISION FUNCTION (100% RESTORED)
def extract_with_gpt_vision(image: Image.Image) -> tuple:
    start_time = time.perf_counter()
    
    try:
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=85, optimize=True)
        base64_image = base64.b64encode(buffer.getvalue()).decode('utf-8')
        
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": """
You are the world's best invoice data extractor. SUPPORTS 100+ LANGUAGES. Extract EXACTLY these fields ONLY:

{
  "ClientName": "customer/buyer name or null",
  "GST": "15-digit GSTIN/TRN/VAT/Tax ID or null",
  "InvoiceNo": "invoice number or null",
  "InvoiceDate": "date (any format) or null", 
  "InvoiceAmount": "FINAL TOTAL amount as NUMBER ONLY or null",
  "DetectedLanguage": "ISO 639-1 code (en,hi,ta,de,fr,ja,zh,ar,es,pt,ru,it,nl,sv,da,no,fi,pl,cs,sk,hu,ro,bg,el,tr,th,vi,ko,id,ms,fil)",
  "InvoiceItems": [
    {
      "LineItemNumber": 1,
      "ItemCode": "code/SKU or null",
      "Description": "item description text",
      "Qty": "quantity NUMBER or null",
      "Unit": "UOM/unit or null", 
      "UnitPrice": "price per unit NUMBER or null",
      "Amount": "line total NUMBER or null"
    }
  ]
}

RULES:
1. Return ONLY valid JSON - NO markdown, NO ```
2. InvoiceItems: Auto-number lines 1,2,3... Extract ALL items (max 100)
3. Numbers: Extract as NUMBER (12500.50) - NO currency symbols
4. Preserve original language text in Description
5. DetectedLanguage: ISO code of MAIN invoice language
6. NULL for missing fields - never guess
7. Look for TOTAL/SUBTOTAL at bottom for InvoiceAmount

Example:
{
  "ClientName": "ABC Corp",
  "GST": "27AAECS9294R1Z5",
  "InvoiceNo": "INV-2025-001",
  "InvoiceDate": "15/12/2025",
  "InvoiceAmount": 12500.50,
  "DetectedLanguage": "en",
  "InvoiceItems": [{"LineItemNumber":1,"ItemCode":"SKU123","Description":"Widget A","Qty":10,"Unit":"pcs","UnitPrice":50.00,"Amount":500.00}]
}
"""
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}},
                        {"type": "text", "text": "Extract invoice data precisely."}
                    ]
                }
            ],
            max_tokens=4000,
            temperature=0.1,
            response_format={"type": "json_object"}
        )
        
        result = response.choices[0].message.content.strip()
        result = re.sub(r'^```json\s*', '', result, flags=re.IGNORECASE)
        result = re.sub(r'```$', '', result, flags=re.MULTILINE)
        
        gpt_time = round((time.perf_counter() - start_time) * 1000, 2)
        parsed = json.loads(result)
        lang = parsed.get("DetectedLanguage", "en")
        
        return parsed, lang, gpt_time

    except Exception as e:
        gpt_time = round((time.perf_counter() - start_time) * 1000, 2)
        return {"error": f"GPT Vision failed: {str(e)}"}, "unknown", gpt_time


def pdf_to_image(content: bytes) -> Image.Image:
    if not convert_from_bytes:
        raise Exception("pip install pdf2image")
    images = convert_from_bytes(content, dpi=220, first_page=1, last_page=1, poppler_path=POPPLER_PATH)
    if not images:
        raise Exception("PDF is empty")
    img = images[0]
    print(f"Success: PDF → {img.width}x{img.height}px")
    return img


def process_image(content: bytes) -> Image.Image:
    img = Image.open(BytesIO(content)).convert("RGB")
    if max(img.size) > 2200:
        ratio = 2200 / max(img.size)
        img = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS)
    print(f"Success: Image → {img.width}x{img.height}px")
    return img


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


async def process_file(content: bytes, filename: str) -> dict:
    ext = Path(filename).suffix.lower()
    timing = {}

    try:
        if ext == ".pdf":
            t0 = time.perf_counter()
            image = pdf_to_image(content)
            timing["pdf_to_image_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            data, lang, gpt_ms = extract_with_gpt_vision(image)
            timing["gpt_vision_ms"] = gpt_ms

        elif ext in {".jpg", ".jpeg", ".png", ".webp"}:
            t0 = time.perf_counter()
            image = process_image(content)
            timing["image_processing_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            data, lang, gpt_ms = extract_with_gpt_vision(image)
            timing["gpt_vision_ms"] = gpt_ms

        else:
            return {"error": "Unsupported format"}

        if "error" in data:
            return data

        translated, orig_lang, to_lang = translate_to_english(data, lang)
        result = {
            "filename": filename,
            "extracted_data": data,
            "language": {"detected": orig_lang, "translated_to": to_lang},
            "timing": timing
        }
        if to_lang:
            result["translated_data"] = translated
        return result

    except Exception as e:
        return {"error": str(e)}


@app.post("/extract")
async def extract(file: UploadFile = File(...)):
    start = time.perf_counter()
    filename = file.filename or "unknown"
    ext = Path(filename).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        return JSONResponse({
            "error": f"Only {', '.join(sorted(ALLOWED_EXTENSIONS))} allowed"
        }, status_code=400)

    content = b""
    while chunk := await file.read(CHUNK_SIZE):
        content += chunk
        if len(content) > MAX_FILE_SIZE:
            return JSONResponse({"error": "File > 2GB"}, status_code=413)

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
    
# After running code Open Swagger UI by navigating to this URL in your browser:http://127.0.0.1:1234/docs






