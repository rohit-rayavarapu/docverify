import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import psycopg
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class FieldEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    value: str = Field(min_length=1)
    page: int = Field(ge=1)
    quote: str = Field(min_length=1)


class ExtractedFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    applicant_name: FieldEvidence | None
    date_of_birth: FieldEvidence | None
    issuer: FieldEvidence | None
    issue_date: FieldEvidence | None
    expiry_date: FieldEvidence | None
    document_number: FieldEvidence | None
    grade: FieldEvidence | None
    language_score: FieldEvidence | None


class SavedDocumentFields(BaseModel):
    document_id: int
    fields: ExtractedFields
    model_name: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)


def request_fields(document_id: int, pages: list[dict]) -> SavedDocumentFields:
    base = os.getenv("AI_SERVICE_URL", "http://ai-service:8081").rstrip("/")
    request = Request(
        f"{base}/extract-fields",
        data=json.dumps({"pages": pages}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=200) as response:
            result = SavedDocumentFields(
                document_id=document_id,
                fields=json.load(response),
                model_name=response.headers.get("X-Model-Name", ""),
                prompt_version=response.headers.get("X-Prompt-Version", ""),
            )
    except HTTPError as error:
        status = error.code if error.code in (503, 504) else 502
        raise HTTPException(status, "The AI service could not extract fields.") from None
    except TimeoutError:
        raise HTTPException(504, "Field extraction timed out.") from None
    except URLError:
        raise HTTPException(503, "The AI service is unavailable.") from None
    except (ValidationError, ValueError):
        raise HTTPException(502, "The AI service returned invalid field data.") from None

    page_text = {page["page"]: page.get("text") or "" for page in pages}
    for name in ExtractedFields.model_fields:
        evidence = getattr(result.fields, name)
        if evidence is None:
            continue
        if (
            not evidence.value.strip()
            or evidence.quote not in page_text.get(evidence.page, "")
            or not field_value_is_supported(name, evidence.value, evidence.quote)
        ):
            raise HTTPException(502, "A field could not be traced to its cited page.")

    return result


def read_saved(db, document_id: int, reviewer_id: int) -> SavedDocumentFields | None:
    row = db.execute(
        """
        SELECT f.fields, f.model_name, f.prompt_version
        FROM documents d
        LEFT JOIN document_fields f ON f.document_id = d.id
        WHERE d.id = %s AND d.applicant_id <> %s
        """,
        (document_id, reviewer_id),
    ).fetchone()

    if row is None:
        raise HTTPException(404, "Document not found.")
    if row[0] is None:
        return None

    return SavedDocumentFields(
        document_id=document_id,
        fields=row[0],
        model_name=row[1],
        prompt_version=row[2],
    )


def get_or_extract_fields(document_id: int, reviewer_id: int) -> SavedDocumentFields:
    try:
        with psycopg.connect(connect_timeout=3) as db:
            saved = read_saved(db, document_id, reviewer_id)
            if saved is not None:
                return saved

            extraction = db.execute(
                """
                SELECT e.pages
                FROM document_extractions e
                JOIN documents d ON d.id = e.document_id
                WHERE d.id = %s AND d.applicant_id <> %s
                """,
                (document_id, reviewer_id),
            ).fetchone()

        if extraction is None:
            raise HTTPException(409, "Run document extraction first.")

        result = request_fields(document_id, extraction[0])

        with psycopg.connect(connect_timeout=3) as db:
            db.execute(
                """
                INSERT INTO document_fields
                    (document_id, fields, model_name, prompt_version)
                SELECT d.id, %s, %s, %s
                FROM documents d
                JOIN document_extractions e ON e.document_id = d.id
                WHERE d.id = %s AND d.applicant_id <> %s
                ON CONFLICT (document_id) DO NOTHING
                """,
                (
                    Jsonb(result.fields.model_dump()),
                    result.model_name,
                    result.prompt_version,
                    document_id,
                    reviewer_id,
                ),
            )

            saved = read_saved(db, document_id, reviewer_id)
            if saved is None:
                raise HTTPException(409, "The extraction changed. Please retry.")
            return saved

    except psycopg.OperationalError:
        raise HTTPException(503, "The application database is unavailable.") from None


def field_value_is_supported(name, value, quote):
    import re

    lines = [line.strip() for line in quote.splitlines() if line.strip()]
    if name != "language_score" or not lines or " ".join(lines[0].lower().split()) != "test results overall":
        return value in quote

    if len(lines) != 3 or " ".join(lines[1].lower().split()) != "listening reading writing speaking band score":
        return False

    band = r"(?:[0-8](?:\.?[05])?|9(?:\.?0)?)"
    skill = rf"{band}\s+(?:\|\s*)?(?:[ABC][12]|BI!)\s+"
    row = re.fullmatch(rf"(?:{skill}){{4}}({band})", lines[2], re.I)
    if not row:
        return False

    raw = row[1]
    expected = raw[0] + "." + raw[1] if len(raw) == 2 else raw
    return value == expected
