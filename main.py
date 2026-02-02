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
import openai
from PIL import Image, ImageEnhance
from dotenv import load_dotenv
import mysql.connector
from mysql.connector import Error
import logging

try:
    from pdf2image import convert_from_bytes
except ImportError:
    convert_from_bytes = None

load_dotenv()

# ========================
# Configuration
# ========================
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Invoice Extractor",
    description="Strict invoice-only processing • Clear user-friendly error messages • Robust & Production Ready",
)

@app.get("/")
def home():
    return JSONResponse({
        "status": "online",
        "message": "Kognitycs Invoice Extractor is running.",
        "docs_url": "/docs"
    })

# Lazy load OpenAI client to prevent startup crashes if dependencies mismatch
_openai_client = None

def get_openai_client():
    global _openai_client
    if _openai_client is None:
        _openai_client = openai.OpenAI()
    return _openai_client

POPPLER_PATH = os.getenv("POPPLER_PATH") # Allow env override, otherwise None (uses system PATH)
if POPPLER_PATH and not os.path.exists(POPPLER_PATH):
    logger.warning(f"Poppler path {POPPLER_PATH} not found → using system PATH")
    POPPLER_PATH = None

ALLOWED_EXTENSIONS = {'.pdf', '.png', '.jpg', '.jpeg', '.webp'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10MB
CHUNK_SIZE = 1024 * 1024
LOW_CONFIDENCE_THRESHOLD = 0.75

# Use env var for folder path, default to relative 'INVOICE-FILES' for production
INVOICE_FOLDER_PATH = os.getenv("INVOICE_FOLDER_PATH", os.path.join(os.getcwd(), "INVOICE-FILES"))
if not os.path.exists(INVOICE_FOLDER_PATH):
    try:
        os.makedirs(INVOICE_FOLDER_PATH, exist_ok=True)
    except Exception as e:
        logger.warning(f"Could not create invoice folder: {e}")

# ========================
# MySQL Setup
# ========================
MYSQL_CONFIG = {
    'host': os.getenv('MYSQL_HOST', 'localhost'),
    'user': os.getenv('MYSQL_USER', 'root'),
    'password': os.getenv('MYSQL_PASSWORD', ''),
    'database': os.getenv('MYSQL_DATABASE', 'kognitycs_invoices'),
    'port': int(os.getenv('MYSQL_PORT', 3306)),
    'autocommit': True,
    'connect_timeout': 10, # prevent long hangs on startup
    # SSL/TLS options might be needed for managed databases (e.g. Aiven, Azure, AWS)
    # 'ssl_ca': os.getenv('MYSQL_SSL_CA'),
    # 'ssl_disabled': False
}
# Only clean up config if values are None
MYSQL_CONFIG = {k: v for k, v in MYSQL_CONFIG.items() if v is not None}

def get_db_connection():
    try:
        return mysql.connector.connect(**MYSQL_CONFIG)
    except Error as e:
        logger.error(f"DB connection failed: {e}")
        return None

def create_database_and_table():
    conn = None
    try:
        temp_config = MYSQL_CONFIG.copy()
        temp_config.pop('database', None)
        conn = mysql.connector.connect(**temp_config)
        cursor = conn.cursor()
        cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{MYSQL_CONFIG.get('database', 'kognitycs_invoices')}`")
        cursor.execute(f"USE `{MYSQL_CONFIG.get('database', 'kognitycs_invoices')}`")
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS invoices (
            id INT AUTO_INCREMENT PRIMARY KEY,
            filename VARCHAR(255) NOT NULL,
            page_no INT NOT NULL,
            vendor_name VARCHAR(255),
            vendor_address TEXT,
            vendor_gst_taxid VARCHAR(150),          -- renamed → main GST (usually supplier)
            supplier_gst_number VARCHAR(150),       -- NEW - explicit Supplier GST
            supplier_pan_number VARCHAR(50),        -- NEW - Supplier PAN
            vendor_email VARCHAR(255),
            vendor_phone VARCHAR(100),
            invoice_number VARCHAR(150),
            invoice_date VARCHAR(50),
            due_date VARCHAR(50),
            purchase_order_number VARCHAR(150),
            currency VARCHAR(50),                   -- header currency
            subtotal DECIMAL(15,2),
            discount DECIMAL(15,2),
            tax_type VARCHAR(100),
            tax_rate DECIMAL(8,2),
            tax_amount DECIMAL(15,2),
            grand_total DECIMAL(15,2),
            payment_terms TEXT,
            bank_details TEXT,
            notes TEXT,
            detected_language VARCHAR(10),
            is_handwritten TINYINT(1) DEFAULT 0,
            source_type VARCHAR(20) DEFAULT 'upload',
            extraction_triggered_at DATETIME NULL,
            line_number INT,
            item_description TEXT,
            quantity DECIMAL(10,2),
            unit_price DECIMAL(15,2),
            item_tax_amount DECIMAL(15,2),
            line_total DECIMAL(15,2),
            line_currency VARCHAR(50),              -- NEW - per line item currency
            gst_breakup_json TEXT,                  -- NEW - GST Details Breakup as JSON string
            raw_json LONGTEXT,
            processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_filename_page (filename, page_no),
            INDEX idx_source (source_type)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)
        conn.commit()
    except Error as e:
        logger.error(f"Table creation failed: {e}")
    finally:
        if conn and conn.is_connected():
            if 'cursor' in locals(): cursor.close()
            conn.close()

def upgrade_schema():
    conn = get_db_connection()
    if not conn: return
    try:
        cursor = conn.cursor()
        # Add new columns if missing
        for col, definition in [
            ("supplier_gst_number", "VARCHAR(150) AFTER vendor_gst_taxid"),
            ("supplier_pan_number", "VARCHAR(50) AFTER supplier_gst_number"),
            ("line_currency", "VARCHAR(50) AFTER line_total"),
            ("gst_breakup_json", "TEXT AFTER line_currency"),
        ]:
            cursor.execute(f"SHOW COLUMNS FROM invoices LIKE '{col.split()[0]}'")
            if not cursor.fetchone():
                cursor.execute(f"ALTER TABLE invoices ADD COLUMN {definition}")
        
        cursor.execute("SHOW COLUMNS FROM invoices LIKE 'source_type'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE invoices ADD COLUMN source_type VARCHAR(20) DEFAULT 'upload' AFTER detected_language")
        cursor.execute("SHOW COLUMNS FROM invoices LIKE 'extraction_triggered_at'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE invoices ADD COLUMN extraction_triggered_at DATETIME NULL AFTER source_type")
        
        conn.commit()
    except Error as e:
        logger.error(f"Schema upgrade failed: {e}")
    finally:
        if 'cursor' in locals(): cursor.close()
        if conn.is_connected(): conn.close()

# create_database_and_table()
# upgrade_schema()

@app.on_event("startup")
def perform_db_initialization():
    """
    Run database initialization on startup.
    This ensures that import errors or connection timeouts don't crash
    the app before it can even start logging or listening on the port.
    """
    logger.info("Startup: Initializing database connection...")
    try:
        create_database_and_table()
        upgrade_schema()
        logger.info("Startup: Database initialization completed.")
    except Exception as e:
        # Log but do not crash the app, so the /health endpoint still works
        logger.error(f"Startup: Database initialization failed: {e}")

# ========================
# Strict Invoice Validation & Extraction
# ========================
def extract_with_gpt_vision(image: Image.Image):
    try:
        # Preprocess image
        image = image.convert("RGB")
        image = ImageEnhance.Sharpness(image).enhance(1.5)
        image = ImageEnhance.Contrast(image).enhance(1.3)

        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=92, optimize=True)
        base64_image = base64.b64encode(buffer.getvalue()).decode('utf-8')

        # Validate client availability
        try:
            gpt_client = get_openai_client()
        except Exception as e:
            logger.error(f"OpenAI Client Initialization Failed: {e}")
            return {"error": "Server configuration error: OpenAI client failed to initialize."}

        response = gpt_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": """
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
  "VendorGST_TaxID": "string or null",           // usually supplier GST
  "SupplierGSTNumber": "string or null",         // explicit supplier GST number
  "SupplierPANNumber": "string or null",         // PAN of supplier
  "VendorEmail": "string or null",
  "VendorPhone": "string or null",
  "InvoiceNumber": "string or null",
  "InvoiceDate": "string or null",
  "DueDate": "string or null",
  "PurchaseOrderNumber": "string or null",
  "Currency": "string or null",                  // document level currency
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
  "GSTDetailsBreakup": [                         // NEW - array of GST breakup rows
    {
      "Description": "string",
      "TaxableAmount": number or null,
      "GSTPercent": number or null,
      "GSTAmount": number or null
    }
  ],
  "ConfidenceScores": { "VendorName": 0.0-1.0, ... },
  "InvoiceItems": [
    {
      "LineNumber": int or null,
      "Description": "string",
      "Quantity": number or null,
      "UnitPrice": number or null,
      "Currency": "string or null",              // NEW - per line currency (if different)
      "TaxAmount": number or null,
      "LineTotal": number or null
    }
  ]
}
"""},
                {"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}},
                    {"type": "text", "text": "Analyze this page carefully. Is it a valid invoice? If yes, extract all fields accurately including line currencies, supplier GST/PAN, and GST breakup table if present. If not → return exact error code."}
                ]}
            ],
            max_tokens=4096,
            temperature=0.0,
            response_format={"type": "json_object"}
        )

        result = response.choices[0].message.content.strip()
        result = re.sub(r'^```json\s*|\s*```$', '', result, flags=re.MULTILINE | re.IGNORECASE)

        try:
            parsed = json.loads(result)
        except json.JSONDecodeError:
            logger.error(f"GPT returned invalid JSON: {result[:300]}...")
            return {"error": "Unable to process the uploaded file."}

        if isinstance(parsed, dict) and "error" in parsed:
            code = parsed["error"]
            mapping = {
                "not_an_invoice": "Uploaded file does not appear to be a valid invoice.",
                "image_not_readable": "Invoice image is not readable. Please upload a clearer file.",
                "handwritten_unclear": "Handwritten content could not be confidently extracted."
            }
            return {"error": mapping.get(code, "Unable to process the uploaded file.")}

        return parsed

    except Exception as e:
        logger.error(f"GPT Vision error: {e}")
        return {"error": "Unable to process the uploaded file."}

# ========================
# Image & PDF Processing (unchanged except calling updated GPT function)
# ========================
def pdf_to_images(content: bytes):
    if not convert_from_bytes:
        raise Exception("pdf2image library is required for PDF processing.")
    # In production/Linux, poppler is usually on the system PATH, so poppler_path=None is fine.
    # If POPPLER_PATH env var is set, use it.
    return convert_from_bytes(content, dpi=300, poppler_path=POPPLER_PATH)

def process_image(content: bytes) -> Image.Image:
    try:
        img = Image.open(BytesIO(content))
        if img.mode != "RGB":
            img = img.convert("RGB")
        if max(img.size) > 3000:
            ratio = 3000 / max(img.size)
            img = img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS)
        return img
    except Exception as e:
        logger.error(f"Image open failed: {e}")
        raise Exception("Invoice image is not readable. Please upload a clearer file.")

async def process_file(content: bytes, filename: str) -> dict:
    start_time = time.perf_counter()
    ext = Path(filename).suffix.lower()

    try:
        invoices = []

        if ext == ".pdf":
            images = pdf_to_images(content)
            for page_num, img in enumerate(images, 1):
                data = extract_with_gpt_vision(img)
                if "error" in data:
                    return {"error": data["error"], "processing_time_seconds": round(time.perf_counter() - start_time, 2)}
                data["page"] = page_num
                invoices.append(data)

        elif ext in {".png", ".jpg", ".jpeg", ".webp"}:
            img = process_image(content)
            data = extract_with_gpt_vision(img)
            if "error" in data:
                return {"error": data["error"], "processing_time_seconds": round(time.perf_counter() - start_time, 2)}
            data["page"] = 1
            invoices.append(data)

        else:
            return {"error": "Unsupported file format.", "processing_time_seconds": round(time.perf_counter() - start_time, 2)}

        clean_invoices = [{k: v for k, v in inv.items() if k != "ConfidenceScores"} for inv in invoices]

        return {
            "filename": filename,
            "page_count": len(invoices),
            "invoices": clean_invoices,
            "status": "success",
            "processing_time_seconds": round(time.perf_counter() - start_time, 2)
        }

    except Exception as e:
        error_msg = str(e) if str(e) in {
            "Invoice image is not readable. Please upload a clearer file.",
            "Uploaded file does not appear to be a valid invoice.",
            "Handwritten content could not be confidently extracted."
        } else "Unable to process the uploaded file."
        return {
            "error": error_msg,
            "processing_time_seconds": round(time.perf_counter() - start_time, 2)
        }

# ========================
# MySQL Storage – Updated
# ========================
def store_in_mysql(result: dict, source_type: str = "upload"):
    conn = get_db_connection()
    if not conn:
        return False

    try:
        cursor = conn.cursor()
        invoices = result.get("invoices", [])
        batch_time = datetime.now() if source_type == "folder" else None
        rows = []

        for invoice in invoices:
            items = invoice.get("InvoiceItems", []) or [{}]
            gst_breakup = json.dumps(invoice.get("GSTDetailsBreakup", []))  # NEW

            full_json = {k: v for k, v in invoice.items() if k not in ("page", "GSTDetailsBreakup")}

            for item in items:
                rows.append((
                    result["filename"],
                    invoice.get("page", 1),
                    invoice.get("VendorName"),
                    invoice.get("VendorAddress"),
                    invoice.get("VendorGST_TaxID"),
                    invoice.get("SupplierGSTNumber"),       # NEW
                    invoice.get("SupplierPANNumber"),       # NEW
                    invoice.get("VendorEmail"),
                    invoice.get("VendorPhone"),
                    invoice.get("InvoiceNumber"),
                    invoice.get("InvoiceDate"),
                    invoice.get("DueDate"),
                    invoice.get("PurchaseOrderNumber"),
                    invoice.get("Currency"),
                    invoice.get("Subtotal"),
                    invoice.get("Discount"),
                    invoice.get("TaxType"),
                    invoice.get("TaxRate"),
                    invoice.get("TaxAmount"),
                    invoice.get("GrandTotal"),
                    invoice.get("PaymentTerms"),
                    invoice.get("BankDetails"),
                    invoice.get("Notes"),
                    invoice.get("DetectedLanguage", "unknown"),
                    0,
                    source_type,
                    batch_time,
                    item.get("LineNumber"),
                    item.get("Description"),
                    item.get("Quantity"),
                    item.get("UnitPrice"),
                    item.get("TaxAmount"),
                    item.get("LineTotal"),
                    item.get("Currency"),                   # NEW - line currency
                    gst_breakup,                            # NEW
                    json.dumps(full_json)
                ))

        if rows:
            cursor.executemany("""
                INSERT INTO invoices (
                    filename, page_no, vendor_name, vendor_address, vendor_gst_taxid,
                    supplier_gst_number, supplier_pan_number,
                    vendor_email, vendor_phone, invoice_number, invoice_date, due_date,
                    purchase_order_number, currency, subtotal, discount, tax_type,
                    tax_rate, tax_amount, grand_total, payment_terms, bank_details,
                    notes, detected_language, is_handwritten, source_type, extraction_triggered_at,
                    line_number, item_description, quantity, unit_price,
                    item_tax_amount, line_total, line_currency, gst_breakup_json, raw_json
                ) VALUES (
                    %s,%s,%s,%s,%s, %s,%s, %s,%s,%s,%s,%s,
                    %s,%s,%s,%s,%s, %s,%s,%s,%s,%s,
                    %s,%s,%s,%s,%s, %s,%s,%s,%s,%s,
                    %s,%s,%s,%s
                )
            """, rows)
            conn.commit()
            logger.info(f"Stored {len(rows)} rows from {result['filename']} [{source_type}]")
            return True
        return False

    except Error as e:
        logger.error(f"MySQL insert error: {e}")
        conn.rollback()
        return False
    finally:
        if 'cursor' in locals():
            cursor.close()
        if conn.is_connected():
            conn.close()

# ========================
# Folder & Upload Endpoints (unchanged)
# ========================
def get_today_files() -> list:
    today = date.today()
    patterns = [os.path.join(INVOICE_FOLDER_PATH, f"*{ext}") for ext in ALLOWED_EXTENSIONS]
    all_files = [f for pattern in patterns for f in glob.glob(pattern)]
    today_files = []
    for file_path in all_files:
        try:
            if datetime.fromtimestamp(os.path.getmtime(file_path)).date() == today:
                today_files.append(file_path)
        except OSError:
            continue
    return today_files

@app.post("/extract-folder")
async def extract_folder():
    total_start = time.perf_counter()
    
    if not os.path.exists(INVOICE_FOLDER_PATH):
        # Instead of erroring, try to create it or warn
        try:
            os.makedirs(INVOICE_FOLDER_PATH, exist_ok=True)
        except:
            raise HTTPException(400, detail="Invoice folder not found on server and could not be created.")

    today_files = get_today_files()
    today_str = date.today().strftime("%Y-%m-%d")

    if not today_files:
        raise HTTPException(404, detail=f"No new files found for today ({today_str}) in {INVOICE_FOLDER_PATH}")

    results = []
    success_count = failed_count = 0

    for file_path in today_files:
        filename = os.path.basename(file_path)
        file_start = time.perf_counter()
        try:
            with open(file_path, "rb") as f:
                content = f.read()

            result = await process_file(content, filename)
            result["processing_time_seconds"] = round(time.perf_counter() - file_start, 2)

            if "error" not in result:
                result["db_stored"] = store_in_mysql(result, "folder")
                success_count += result.get("page_count", 0)
            else:
                failed_count += 1

            results.append({"file": filename, "result": result})

        except Exception as e:
            failed_count += 1
            results.append({
                "file": filename,
                "error": "Unable to process the uploaded file.",
                "processing_time_seconds": round(time.perf_counter() - file_start, 2)
            })

    total_time = round(time.perf_counter() - total_start, 2)

    return JSONResponse({
        "status": "completed",
        "date_processed": today_str,
        "files_found_today": len(today_files),
        "successful_pages": success_count,
        "failed_files": failed_count,
        "total_processing_time_seconds": total_time,
        "details": results
    })

@app.post("/extract")
async def extract(file: UploadFile = File(...)):
    start_time = time.perf_counter()
    filename = file.filename or "unknown.file"
    ext = Path(filename).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, detail="Unsupported file type. Allowed: PDF, PNG, JPG, JPEG, WEBP")

    content = b""
    while chunk := await file.read(CHUNK_SIZE):
        content += chunk
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(413, detail="File too large (max 10MB)")

    result = await process_file(content, filename)
    result["processing_time_seconds"] = round(time.perf_counter() - start_time, 2)

    if "error" not in result:
        result["db_stored"] = store_in_mysql(result, "upload")

    return JSONResponse(result)

# ========================
# Server Startup
# ========================
if __name__ == "__main__":
    import uvicorn
    today = date.today().strftime("%Y-%m-%d")
    port = int(os.getenv("PORT", 2027))
    host = os.getenv("HOST", "0.0.0.0") # Bind to all interfaces for production

    print("\n" + "="*80)
    print("  KOGNITYCS INVOICE EXTRACTOR v6.7 - PRODUCTION READY")
    print("="*80)
    print(f"  Date                         : {today}")
    print(f"  Invoice Folder               : {INVOICE_FOLDER_PATH}")
    print("  Features:")
    print("   • Per-line currency")
    print("   • SupplierGSTNumber & SupplierPANNumber")
    print("   • GSTDetailsBreakup (stored as JSON)")
    print(f"  Server running at: http://{host}:{port}")
    print(f"  Poppler Path                 : {POPPLER_PATH if POPPLER_PATH else 'System PATH'}")
    print("="*80 + "\n")

    uvicorn.run(app, host=host, port=port)
