import json
import os
import re
from pathlib import Path
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field


PROMPT_VERSION = "v1"
PROMPT_FILE = Path(__file__).parent / "prompts" / PROMPT_VERSION / "extract_fields.txt"


class FieldEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    value: str = Field(min_length=1)
    page: int = Field(ge=1)
    quote: str = Field(min_length=1)


class DocumentFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    applicant_name: FieldEvidence | None
    date_of_birth: FieldEvidence | None
    issuer: FieldEvidence | None
    issue_date: FieldEvidence | None
    expiry_date: FieldEvidence | None
    document_number: FieldEvidence | None
    grade: FieldEvidence | None
    language_score: FieldEvidence | None


def resolve_applicant_name(text_by_page, model_evidence):
    # Recover a missing field only from an explicit, unambiguous label.
    labels = {}
    for page_number, text in text_by_page.items():
        for line in text.splitlines():
            label, separator, raw = line.partition(":")
            if not separator or label.strip().casefold() not in {"applicant", "applicant name"}:
                continue
            value = raw.strip()
            if value:
                key = " ".join(value.casefold().split())
                labels.setdefault(key, FieldEvidence(value=value, page=page_number, quote=line))

    if not labels:
        return model_evidence
    if len(labels) != 1:
        return None

    key, candidate = next(iter(labels.items()))
    if key in {"unknown", "none", "null", "n/a", "na", "not provided", "not available", "redacted"}:
        return None
    if "@" in candidate.value:
        return None
    if model_evidence is not None:
        model_name = " ".join(model_evidence.value.casefold().split())
        return model_evidence if model_name == key else None

    # Limit the fallback to plain name-like values. Leave complex layouts
    # to the model and reviewer rather than copying an entire OCR line.
    if len(candidate.value) > 120 or len(candidate.value.split()) > 8:
        return None
    if not re.fullmatch(r"[^\W\d_]+(?:[ '\u2019.\-]+[^\W\d_]+)*\.?", candidate.value):
        return None
    return candidate


def extract_fields(pages: list[dict]) -> DocumentFields:
    text_by_page = {
        page["page"]: page["text"]
        for page in pages
        if isinstance(page.get("text"), str) and page["text"].strip()
    }

    if not text_by_page:
        return DocumentFields(**{name: None for name in DocumentFields.model_fields})

    payload = {
        "model": os.environ["CHAT_MODEL"],
        "stream": False,
        "format": DocumentFields.model_json_schema(),
        "options": {"temperature": 0},
        "messages": [
            {"role": "system", "content": PROMPT_FILE.read_text(encoding="utf-8")},
            {"role": "user", "content": json.dumps({"pages": pages})},
        ],
    }

    base_url = os.environ["OLLAMA_URL"].rstrip("/")
    request = Request(
        f"{base_url}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urlopen(request, timeout=180) as response:
        reply = json.load(response)

    fields = DocumentFields.model_validate_json(reply["message"]["content"])
    for name in DocumentFields.model_fields:
        evidence = getattr(fields, name)
        if evidence is None:
            continue
        source = text_by_page.get(evidence.page, "")
        if (
            not evidence.value.strip()
            or not evidence.quote.strip()
            or evidence.quote not in source
            or evidence.value not in evidence.quote
        ):
            setattr(fields, name, None)

    fields.applicant_name = resolve_applicant_name(text_by_page, fields.applicant_name)
    return fields
