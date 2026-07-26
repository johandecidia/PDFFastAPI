import logging
import os
import tempfile

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile

from app import service
from app.document_reader import read_document
from app.extraction import PurchaseOrderExtractionEngine
from app.profiles import FileProfileRepository, ProfileRepository
from app.profiles.resolver import ProfileResolutionError
from app.schemas import ExtractionResponse

logger = logging.getLogger("pdf_extractor")

app = FastAPI(title="PDF Purchase Order Extractor")

# Built once at startup. Loading validates every profile and fails loudly on a duplicate
# profile_key or an invalid definition.
_repository = FileProfileRepository()
_engine = PurchaseOrderExtractionEngine()


def get_repository() -> ProfileRepository:
    return _repository


def get_engine() -> PurchaseOrderExtractionEngine:
    return _engine


@app.get("/")
async def root():
    return {"service": "pdf-purchase-order-extractor", "status": "ok"}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/v1/purchase-orders/extract", response_model=ExtractionResponse)
async def extract_purchase_order(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
    profile_key: str | None = Form(default=None),
    repository: ProfileRepository = Depends(get_repository),
    engine: PurchaseOrderExtractionEngine = Depends(get_engine),
):
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=422, detail="Only PDF files are accepted")

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(await file.read())
        tmp_path = tmp.name

    try:
        document = read_document(tmp_path)
    except Exception:
        logger.exception("Failed to read uploaded PDF")
        raise HTTPException(
            status_code=422, detail="The uploaded file could not be read as a PDF"
        )
    finally:
        os.unlink(tmp_path)

    if not document.full_text.strip():
        return service.textless_response()

    try:
        return service.extract_purchase_order(
            document, repository, engine, language=language, profile_key=profile_key
        )
    except ProfileResolutionError as exc:
        # Controlled client error (unknown profile_key, unsupported language, ...).
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    except HTTPException:
        raise
    except Exception:
        logger.exception("Purchase order extraction failed")
        raise HTTPException(status_code=500, detail="Internal extraction error")
