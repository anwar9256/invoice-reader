import base64
import json
import time
import re
import glob
import os
from io import BytesIO
from pathlib import Path
from datetime import datetime, date

from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

import openai
from PIL import Image, ImageEnhance
from dotenv import load_dotenv
import logging

try:
    from pdf2image import convert_from_bytes
except ImportError:
    convert_from_bytes = None

# ========================
# Environment
# ========================
load_dotenv()

# ========================
# Logging
# ========================
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ========================
# FastAPI App
# ========================
app = FastAPI(
    title="Invoice Extractor",
    description="Strict invoice-only processing • Clear user-friendly error messages • Robust & Production Ready",
)

# ========================
# CORS
# ========================
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ========================
# Health Check
# ========================
@app.get("/")
def home():
    return JSONResponse({
        "status": "online",
        "message": "Kognitycs Invoice Extractor is running (No DB Mode).",
        "docs_url": "/docs"
    })

# ========================
# OpenAI Client (Lazy)
# ========================
_openai_client = None

def get_openai_client():
    global _openai_client
    if _openai_client is None:
        _openai_client = openai.OpenAI()
    return _openai_client

# ========================
# Configuration
# ========================
POPPLER_PATH = os.getenv("POPPLER_PATH")
if POPPLER_PATH and not os.path.exists(POPPLER_PATH):
    logger.warning(f"Poppler path {POPPLER_PATH} not found → using system PATH")
    POPPLER_PATH = None

ALLOWED_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg', '.webp'}
MAX_FILE_SIZE = 10 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
LOW_CONFIDENCE_THRESHOLD = 0.75

INVOICE_FOLDER_PATH = os.getenv(
    "INVOICE_FOLDER_PATH",
    os.path.join(os.getcwd(), "INVOICE-FILES")
)

if not os.path.exists(INVOICE_FOLDER_PATH):
    os.makedirs(INVOICE_FOLDER_PATH, exist_ok=True)

# ========================
# GPT Vision Extraction (UNCHANGED)
# ========================
def extract_with_gpt_vision(image: Image.Image):
    try:
        image = image.convert("RGB")
        image = ImageEnhance.Sharpness(image).enhance(1.5)
        image = ImageEnhance.Contrast(image).enhance(1.3)

        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=92, optimize=True)
        base64_image = base64.b64encode(buffer.getvalue()).decode("utf-8")

        gpt_client = get_openai_client()

        response = gpt_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": """
You are an expert invoice validator and data extractor. Your job is to FIRST determine if the page is a genuine invoice.

Strict rules:
- If the page is NOT an invoice (receipt, quotation, PO, delivery note, resume, letter, photo, blank, etc.), return exactly: {"error": "not_an_invoice"}
- If too blurry, dark, unreadable → {"error": "image_not_readable"}
- If handwritten but illegible/unclear → {"error": "handwritten_unclear"}
- ONLY if it is clearly a proper invoice, extract in valid JSON below.

Return ONLY valid JSON. No explanations, no markdown.

{
  "VendorName": "string or null",
  "VendorAddress": "string or null",
  "VendorGST_TaxID": "string or null",
  "SupplierGSTNumber": "string or null",
  "SupplierPANNumber": "string or null",
  "VendorEmail": "string or null",
  "VendorPhone": "string or null",
  "InvoiceNumber": "string or null",
  "InvoiceDate": "string or null",
  "DueDate": "string or null",
  "PurchaseOrderNumber": "string or null",
  "Currency": "string or null",
  "Subtotal": number or null,
  "Discount": number or null,
  "TaxType": "string or null",
  "TaxRate": number or null,
  "TaxAmount": number or null,
  "GrandTotal": number or null,
  "PaymentTerms": "string or null",
  "BankDetails": "string or null",
  "Notes": "string or null",
  "DetectedLanguage": "en|hi|mr|ta|kn|etc",
  "GSTDetailsBreakup": [
    {
      "Description": "string",
      "TaxableAmount": number or null,
      "GSTPercent": number or null,
      "GSTAmount": number or null
    }
  ],
  "ConfidenceScores": { "VendorName": 0.0-1.0 },
  "InvoiceItems": [
    {
      "LineNumber": int or null,
      "Description": "string",
      "Quantity": number or null,
      "UnitPrice": number or null,
      "Currency": "string or null",
      "TaxAmount": number or null,
      "LineTotal": number or null
    }
  ]
}
"""
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}},
                        {"type": "text", "text": "Analyze this page carefully."}
                    ]
                }
            ],
            max_tokens=4096,
            temperature=0.0,
            response_format={"type": "json_object"}
        )

        result = response.choices[0].message.content.strip()
        parsed = json.loads(result)

        if "error" in parsed:
            mapping = {
                "not_an_invoice": "Uploaded file does not appear to be a valid invoice.",
                "image_not_readable": "Invoice image is not readable.",
                "handwritten_unclear": "Handwritten content could not be confidently extracted."
            }
            return {"error": mapping.get(parsed["error"], "Unable to process file.")}

        return parsed

    except Exception as e:
        logger.error(f"GPT Vision error: {e}")
        return {"error": "Unable to process the uploaded file."}

# ========================
# PDF & Image Processing
# ========================
def pdf_to_images(content: bytes):
    if not convert_from_bytes:
        raise Exception("pdf2image required")
    return convert_from_bytes(content, dpi=300, poppler_path=POPPLER_PATH)

def process_image(content: bytes):
    img = Image.open(BytesIO(content))
    if img.mode != "RGB":
        img = img.convert("RGB")
    return img

# ========================
# Core Processor
# ========================
async def process_file(content: bytes, filename: str):
    invoices = []
    ext = Path(filename).suffix.lower()

    if ext == ".pdf":
        for i, img in enumerate(pdf_to_images(content), 1):
            data = extract_with_gpt_vision(img)
            if "error" in data:
                return {"error": data["error"]}
            data["page"] = i
            invoices.append(data)

    else:
        img = process_image(content)
        data = extract_with_gpt_vision(img)
        if "error" in data:
            return {"error": data["error"]}
        data["page"] = 1
        invoices.append(data)

    clean = [{k: v for k, v in inv.items() if k != "ConfidenceScores"} for inv in invoices]

    return {
        "filename": filename,
        "page_count": len(clean),
        "invoices": clean,
        "status": "success"
    }

# ========================
# APIs
# ========================
@app.post("/extract")
async def extract(file: UploadFile = File(...)):
    content = b""
    while chunk := await file.read(CHUNK_SIZE):
        content += chunk
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(413, "File too large")
    return JSONResponse(await process_file(content, file.filename))
