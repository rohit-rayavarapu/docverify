import json
import os
import re
from pathlib import Path
from typing import Literal
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field


PROMPT_VERSION = "v2"
PROMPT_FILE = Path(__file__).parent / "prompts" / PROMPT_VERSION / "classify.txt"

# Permit a printed serial number before the title, as seen on scanned memos.
MEMO_HEADING = re.compile(
    r"^[^\w\n]*(?:(?:[a-z]{0,5}[-/]?)?\d[\d/-]*[ \t]+)?"
    r"(memorandum[ \t]+of[ \t]+marks)\b",
    re.IGNORECASE | re.MULTILINE,
)
SUBJECT_LABEL = re.compile(r"\b(?:subjects?|courses?)\b", re.IGNORECASE)
RESULT_LABEL = re.compile(r"\b(?:marks?|grades?|credits?|results?|total)\b", re.IGNORECASE)
TITLE_SUFFIX = re.compile(
    r"[\W_]*(?:[a-z]{1,3}|(?:memo[ ._-]*)?(?:no|number)[.: #_-]*[a-z0-9/-]*"
    r"|[a-z._: -]{0,15}\d[\d /-]*)?[\W_]*", re.IGNORECASE
)


def supported_memo_heading(text: str) -> str | None:
    for match in MEMO_HEADING.finditer(text):
        suffix, _, body = text[match.end():].partition("\n")
        if not TITLE_SUFFIX.fullmatch(suffix):
            continue
        for line in body.splitlines():
            if SUBJECT_LABEL.search(line) and RESULT_LABEL.search(line):
                return match.group(1)
    return None


class Classification(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    document_type: Literal[
        "Transcript", "Degree certificate", "Language certificate", "Other", "Unknown"
    ]
    page: int | None = Field(ge=1)
    quote: str | None


def unknown() -> Classification:
    return Classification(document_type="Unknown", page=None, quote=None)


def supported_ielts_ukvi_heading(text: str) -> str | None:
    lines = text.splitlines()
    normalized = {" ".join(line.casefold().split()) for line in lines}
    required = {
        "test report form",
        "listening reading writing speaking band score",
    }
    if not required.issubset(normalized):
        return None
    for line in lines:
        if " ".join(line.casefold().split()) == "ielts academic for ukvi":
            return line.strip()
    return None


def classify_document(pages: list[dict]) -> Classification:
    text_by_page = {
        page["page"]: page["text"]
        for page in pages
        if isinstance(page.get("text"), str) and page["text"].strip()
    }
    if not text_by_page:
        return unknown()

    for page_number, text in sorted(text_by_page.items()):
        heading = supported_ielts_ukvi_heading(text)
        if heading:
            return Classification(
                document_type="Language certificate", page=page_number, quote=heading
            )

    base_url = os.environ["OLLAMA_URL"].rstrip("/")
    payload = {
        "model": os.environ["CHAT_MODEL"],
        "stream": False,
        "format": Classification.model_json_schema(),
        "options": {"temperature": 0},
        "messages": [
            {"role": "system", "content": PROMPT_FILE.read_text(encoding="utf-8")},
            {"role": "user", "content": json.dumps({"pages": pages})},
        ],
    }
    request = Request(
        f"{base_url}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=180) as response:
        reply = json.load(response)
    result = Classification.model_validate_json(reply["message"]["content"])
    if result.document_type in {"Transcript", "Unknown"}:
        for page_number, text in sorted(text_by_page.items()):
            heading = supported_memo_heading(text)
            if heading:
                return Classification(document_type="Transcript", page=page_number, quote=heading)

    if result.document_type == "Unknown":
        return unknown()

    source_text = text_by_page.get(result.page, "")
    if not result.quote or not result.quote.strip() or result.quote not in source_text:
        return unknown()
    return result
