import io
import json
import os
import re
import traceback
import zipfile
import asyncio

from typing import Dict, List, Optional, Any

from dotenv import load_dotenv
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse
import pandas as pd
from docx import Document
from docx.oxml.ns import qn
from docx.shared import RGBColor
from openai import AsyncOpenAI
from pydantic import BaseModel

load_dotenv()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
client = AsyncOpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

app = FastAPI(title="Excel → Documents Batch Generator (Robust Replacement)")

PLACEHOLDER_PATTERN = re.compile(r"<<([A-Za-z0-9_]+)>>")


class PreviewResponse(BaseModel):
    columns: List[str]
    total_rows: int
    sample_rows: List[Dict[str, Any]]
    detected_placeholders: List[str]


def parse_row_range(range_str: str, max_row: int) -> List[int]:
    if not range_str:
        return []
    cleaned = range_str.lower().replace("row", "").replace("rows", "").replace(" ", "").strip()
    if cleaned in ("all", "*"):
        return list(range(1, max_row + 1))
    if re.match(r'^\d+$', cleaned):
        row = int(cleaned)
        return [row] if 1 <= row <= max_row else []
    range_match = re.match(r'^(\d+)(?:to|-)(\d+)$', cleaned)
    if range_match:
        start, end = map(int, range_match.groups())
        if 1 <= start <= end <= max_row:
            return list(range(start, end + 1))
        return []
    if "," in cleaned:
        try:
            rows = [int(x) for x in cleaned.split(",") if x.isdigit()]
            return [r for r in sorted(set(rows)) if 1 <= r <= max_row]
        except:
            pass
    return []


def extract_placeholders(doc: Document) -> set:
    """
    Extracts placeholders from paragraphs, tables, headers, and footers.
    Checks `para.text` to catch placeholders split across runs.
    """
    placeholders = set()
    
    def check_text(text):
        if text:
            placeholders.update(PLACEHOLDER_PATTERN.findall(text))

    # Sections (Headers/Footers)
    for section in doc.sections:
        for header in [section.header, section.first_page_header, section.even_page_header]:
            if header:
                for para in header.paragraphs:
                    check_text(para.text)
        for footer in [section.footer, section.first_page_footer, section.even_page_footer]:
            if footer:
                for para in footer.paragraphs:
                    check_text(para.text)
 
    # Body paragraphs
    for para in doc.paragraphs:
        check_text(para.text)

    # Tables
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    check_text(para.text)
                    
    return placeholders


async def generate_row_content(
    placeholders: List[str],
    row: pd.Series,
    prompts: List[str],
    identifier: str = ""
) -> Dict[str, str]:
    if not client or not prompts:
        result = {}
        for ph in placeholders:
            ph_upper = ph.upper()
            for col, val in row.items():
                if col.upper() == ph_upper:
                    result[ph] = str(val).strip()
                    break
            else:
                result[ph] = ""
        return result
 
    row_str = "\n".join(f"• {k}: {v}" for k, v in row.items() if pd.notna(v) and str(v).strip())
    
    # Clearly instruct the model to populate ALL fields and use JSON
    user_prompt = f"""
Row identifier: {identifier or '(no ID)'}
 
Row data:
{row_str}
 
User instructions / prompts:
{chr(10).join(f"{i+1}. {p}" for i, p in enumerate(prompts)) if prompts else "(use row data directly)"}
 
Generate content ONLY for these exact placeholders:
{', '.join(placeholders)}
 
IMPORTANT:
1. You must generate valid content for EVERY single placeholder listed above.
2. Do not leave "Field of Invention" or "Claims" empty if they are requested.
3. Return **ONLY** a single valid JSON object.
 
Example JSON:
{{"TITLE": "generated title", "FIELD_OF_INVENTION": "full text...", "CLAIMS": "1. A system..."}}
"""
    
    max_retries = 3
    base_delay = 2

    for attempt in range(max_retries):
        try:
            resp = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "You are a precise document generation assistant. You must output valid JSON containing all requested fields."},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.35,
                max_tokens=14000, # Increased buffer to allow long "Claims" sections
                response_format={"type": "json_object"} # Enforce valid JSON structure
            )
            text = resp.choices[0].message.content.strip()
            
            try:
                data = json.loads(text)
                
                # Normalize keys and values
                result = {k.strip(): str(v).strip() for k, v in data.items() if k.strip() in placeholders}
 
                # Fallback fill from Excel for any MISSING keys
                for ph in placeholders:
                    if ph not in result or not result[ph]: # If missing or empty
                        ph_upper = ph.upper()
                        for col, val in row.items():
                            if col.upper() == ph_upper:
                                result[ph] = str(val).strip()
                                break
                                
                return result
                
            except json.JSONDecodeError:
                if attempt == max_retries - 1:
                    return {ph: "[JSON Parse Error]" for ph in placeholders}
                continue # Retry on bad JSON
                
        except Exception as e:
            # Handle Rate Limits / Overload
            error_str = str(e).lower()
            if "429" in error_str or "rate" in error_str or "capacity" in error_str:
                if attempt < max_retries - 1:
                    wait_time = base_delay * (2 ** attempt)
                    print(f"Rate limit hit for {identifier}. Retrying in {wait_time}s...")
                    await asyncio.sleep(wait_time)
                    continue
            
            traceback.print_exc()
            return {ph: f"[Error: {str(e)}]" for ph in placeholders}

    return {ph: "[Failed]" for ph in placeholders}


def highlight_prohibited_words_in_paragraph(paragraph, prohibited_set: set):
    """
    Scans the paragraph for prohibited words and highlights them in RED/BOLD.
    Handling runs is tricky because a word might be split. 
    Simple approach: Regex replace in full text (destroying formatting) 
    OR iterate runs (missing split words).
    
    Given the 'Robust Replacement' strategy used earlier, we can apply a similar 
    regex strategy to inject highlighted runs.
    """
    if not prohibited_set:
        return

    # Check if any prohibited word exists in the text
    text = paragraph.text.lower()
    if not any(pw.lower() in text for pw in prohibited_set):
        return

    for run in paragraph.runs:
        run_text = run.text
        # Quick check
        if not any(pw.lower() in run_text.lower() for pw in prohibited_set):
            continue
            
        # Let's use the regex split method on the run text
        pattern = re.compile(r"(?i)(" + "|".join(re.escape(w) for w in prohibited_set) + r")")
        if pattern.search(run_text):
            # Best effort: Highlight the existing run in Red if it contains a prohibited word.
            run.font.color.rgb = RGBColor(255, 0, 0)
            run.font.bold = True

def replace_placeholders_in_doc(doc: Document, context: Dict[str, str], prohibited_words: List[str] = None):
    """
    Guaranteed replacement for ALL placeholders using Regex.
    Stategy:
    1. Detects placeholders using Regex on the full paragraph text (handling split runs).
    2. Uses a dictionary lookup with case-insensitivity.
    3. Handles substring collisions (e.g. TITLE vs TITLE_1) by parsing tokens atomically.
    4. Preserves formatting by keeping the first run and only clearing subsequent ones.
    5. Highlights prohibited words if found.
    """
    
    prohibited_set = set(p.lower() for p in (prohibited_words or []) if p.strip())
    
    # Normalize context keys to UPPER CASE for robust lookup
    context_map = {k.upper().strip(): str(v) if v is not None else "" for k, v in context.items()}
    
    # Regex to find <<TOKEN>>. Group 1 is the token.
    pattern = re.compile(r"<<([A-Za-z0-9_]+)>>")

    def replacer(match):
        """Callback to replace match with value from context."""
        key = match.group(1).upper().strip()
        return context_map.get(key, match.group(0))

    def process_paragraph(paragraph):
        # 1. Replacement Logic
        full_text = paragraph.text
        if "<<" in full_text:
            new_text = pattern.sub(replacer, full_text)
            # Formatting Preservation Strategy:
            if new_text != full_text:
                runs = paragraph.runs
                if runs:
                    runs[0].text = new_text
                    for run in runs[1:]:
                        run.text = ""
                else:
                    paragraph.add_run(new_text)

        # 2. Prohibited Words Logic (Applied after replacement)
        if prohibited_set:
            highlight_prohibited_words_in_paragraph(paragraph, prohibited_set)

    # Body
    for para in doc.paragraphs:
        process_paragraph(para)

    # Tables
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for para in cell.paragraphs:
                    process_paragraph(para)

    # Headers & Footers
    for section in doc.sections:
        for header in [section.header, section.first_page_header, section.even_page_header]:
            if header:
                for para in header.paragraphs:
                    process_paragraph(para)
        for footer in [section.footer, section.first_page_footer, section.even_page_footer]:
            if footer:
                for para in footer.paragraphs:
                    process_paragraph(para)


@app.post("/generate-documents")
async def generate_documents(
    excel: UploadFile = File(...),
    template: UploadFile = File(...),
    prompts: List[str] = Form(default_factory=list),
    row_range: str = Form(None),
    id_column: str = Form("Identifier"),
    title_column: Optional[str] = Form(None),
    prohibited_words: Optional[str] = Form(None),
):
    try:
        excel_bytes = await excel.read()
        df = pd.read_excel(io.BytesIO(excel_bytes), dtype=str)
        df = df.fillna("")
    except Exception as e:
        raise HTTPException(400, f"Excel error: {str(e)}")
 
    if df.empty:
        raise HTTPException(400, "Excel is empty")
 
    total_rows = len(df)
    columns = df.columns.tolist()
 
    if id_column not in columns:
        raise HTTPException(400, f"Column '{id_column}' not found.")
 
    try:
        template_bytes = await template.read()
        template_doc = Document(io.BytesIO(template_bytes))
        placeholders = extract_placeholders(template_doc)
    except Exception as e:
        raise HTTPException(400, f"Template error: {str(e)}")
 
    if not placeholders:
        raise HTTPException(400, "No <<PLACEHOLDER>> found in template")
 
    # Parse prohibited words
    prohibited_list = [w.strip() for w in prohibited_words.split(",")] if prohibited_words else []

    if not row_range:
        sample = df.head(5).to_dict("records")
        return JSONResponse(PreviewResponse(
            columns=columns,
            total_rows=total_rows,
            sample_rows=sample,
            detected_placeholders=sorted(placeholders)
        ).dict())
 
    selected = parse_row_range(row_range, total_rows)
    if not selected:
        raise HTTPException(422, f"Invalid range '{row_range}' (max row: {total_rows})")
 
    # Parallel Generation
    tasks = []
    row_metadata = [] 

    for row_num in selected:
        idx = row_num - 1
        row = df.iloc[idx]
        identifier = str(row.get(id_column, f"row-{row_num:03d}")).strip()
        
        row_metadata.append({
            "row_num": row_num,
            "row": row,
            "identifier": identifier,
            "title": str(row.get(title_column or "", "")).strip()
        })
        
        tasks.append(generate_row_content(
            list(placeholders),
            row,
            [p.strip() for p in prompts if p.strip()],
            identifier
        ))

    print(f"Starting parallel generation for {len(tasks)} rows...")
    generated_contexts = await asyncio.gather(*tasks)
    print("Parallel generation complete.")

    # Assembly
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for metadata, context in zip(row_metadata, generated_contexts):
            identifier = metadata["identifier"]
            title = metadata["title"]
            
            fname_base = title or identifier
            safe_name = re.sub(r'[^a-zA-Z0-9_-]+', '_', fname_base)
            filename = f"{safe_name}.docx"

            doc = Document(io.BytesIO(template_bytes))
            
            # Pass prohibited list to replacer
            replace_placeholders_in_doc(doc, context, prohibited_list)
 
            buf = io.BytesIO()
            doc.save(buf)
            buf.seek(0)
            zf.writestr(filename, buf.getvalue())
 
    zip_buffer.seek(0)
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=generated_documents.zip"}
    )

@app.get("/health")
def health():
    return {"status": "ok", "llm": bool(client)}

# Helper to serve frontend
@app.get("/")
async def serve_frontend():
    if os.path.exists("index.html"):
        return FileResponse("index.html")
    if os.path.exists("static/index.html"):
        return FileResponse("static/index.html", media_type="text/html")
    return JSONResponse({"message": "Backend running. Upload index.html to root to see UI."})

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=1234)