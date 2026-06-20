import tempfile
import os

from fastapi import FastAPI, UploadFile, File, HTTPException

from app.pdf_reader import extract_text_from_pdf
from app.parser import parse_mcr_purchase_order
from app.schemas import ExtractionResponse

app = FastAPI(title="PDF Purchase Order Extractor")


@app.get("/")
async def root():
    return {"service": "pdf-purchase-order-extractor", "status": "ok"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/v1/purchase-orders/extract", response_model=ExtractionResponse)
async def extract_purchase_order(file: UploadFile = File(...)):
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=422, detail="Only PDF files are accepted")

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name

    try:
        text = extract_text_from_pdf(tmp_path)
    finally:
        os.unlink(tmp_path)

    if not text.strip():
        raise HTTPException(status_code=422, detail="No text could be extracted from the PDF")

    return parse_mcr_purchase_order(text)
