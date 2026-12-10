import subprocess
import tempfile
import os
from fastapi import Response
from report_pipeline import generate_report
from verifier import DocumentCitation
from field_extractor import DocumentFields, extract_fields
from field_extractor import PROMPT_VERSION as FIELD_PROMPT_VERSION
from urllib.error import URLError
from pydantic import BaseModel, Field
from classifier import PROMPT_VERSION, Classification, classify_document
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from extract import extract_document
app = FastAPI(title="DocVerify Extraction Service")
MAX_FILE_BYTES = 5 * 1024 * 1024

FILE_SUFFIXES = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/extract")
async def extract_upload(request: Request):
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    suffix = FILE_SUFFIXES.get(media_type)

    if suffix is None:
        raise HTTPException(415, "Supported file types are PDF, JPEG, and PNG.")

    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / f"document{suffix}"
        size = 0

        with source.open("wb") as output:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_FILE_BYTES:
                    raise HTTPException(413, "The document exceeds the 5 MiB limit.")
                output.write(chunk)

        if size == 0:
            raise HTTPException(422, "The document is empty.")

        try:
            result = await run_in_threadpool(extract_document, source)
        except subprocess.TimeoutExpired:
            raise HTTPException(504, "Document extraction timed out.") from None
        except (ValueError, subprocess.CalledProcessError):
            raise HTTPException(422, "The document could not be read.") from None

    return {"status": result["status"], "pages": result["pages"]}

class PageForClassification(BaseModel):
    page: int = Field(ge=1)
    text: str | None


class ClassificationRequest(BaseModel):
    pages: list[PageForClassification] = Field(min_length=1)


class ClassificationResponse(Classification):
    model_name: str
    prompt_version: str


@app.post("/classify", response_model=ClassificationResponse)
def classify_pages(request: ClassificationRequest):
    pages = [page.model_dump() for page in request.pages]

    try:
        result = classify_document(pages)
    except TimeoutError:
        raise HTTPException(504, "Document classification timed out.") from None
    except URLError:
        raise HTTPException(503, "The model service is unavailable.") from None
    except (ValueError, KeyError):
        raise HTTPException(502, "The model returned an invalid response.") from None

    return ClassificationResponse(
        **result.model_dump(),
        model_name=os.environ["CHAT_MODEL"],
        prompt_version=PROMPT_VERSION,
    )

class FieldExtractionRequest(BaseModel):
    pages: list[PageForClassification] = Field(min_length=1)


@app.post("/extract-fields", response_model=DocumentFields)
def extract_document_fields(request: FieldExtractionRequest, response: Response):
    pages = [page.model_dump() for page in request.pages]

    try:
        fields = extract_fields(pages)
    except TimeoutError:
        raise HTTPException(504, "Field extraction timed out.") from None
    except URLError:
        raise HTTPException(503, "The model service is unavailable.") from None
    except (ValueError, KeyError):
        raise HTTPException(502, "The model returned invalid field data.") from None

    response.headers["X-Model-Name"] = os.environ["CHAT_MODEL"]
    response.headers["X-Prompt-Version"] = FIELD_PROMPT_VERSION
    return fields



class ReportRequest(BaseModel):
    submitted_type: str = Field(min_length=1)
    detected_type: str = Field(min_length=1)
    pages: list[PageForClassification] = Field(min_length=1)
    fields: DocumentFields
    classification_citation: DocumentCitation | None
    english_required: bool | None


@app.post("/verification-report")
def create_verification_report(request: ReportRequest, response: Response):
    try:
        report = generate_report(
            submitted_type=request.submitted_type,
            detected_type=request.detected_type,
            pages=[page.model_dump() for page in request.pages],
            fields=request.fields.model_dump(),
            classification_citation=request.classification_citation,
            english_required=request.english_required,
        )
    except TimeoutError:
        raise HTTPException(504, "Report generation timed out.") from None
    except URLError:
        raise HTTPException(503, "The model service is unavailable.") from None

    response.headers["X-Model-Name"] = os.environ["CHAT_MODEL"]
    response.headers["X-Prompt-Version"] = "v1"
    return report