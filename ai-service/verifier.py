import json
import os
import re
from pathlib import Path
from typing import Literal
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field

from classifier import supported_ielts_ukvi_heading, supported_memo_heading


PROMPT_VERSION = "v1"
PROMPT_FILE = Path(__file__).parent / "prompts" / PROMPT_VERSION / "verify.txt"

KNOWN_CATEGORIES = {"Transcript", "Degree certificate", "Language certificate", "Other"}
CATEGORY_RULE_ID = "DV-RULE-001"
CATEGORY_RULE_VERSION = 1
MISMATCH_CHUNK = 1
UNCLEAR_CHUNK = 2
MATCH_CHUNK = 3


class DocumentCitation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    page: int = Field(ge=1)
    quote: str = Field(min_length=1)


class KnowledgeCitation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_id: str = Field(min_length=1)
    source_version: int = Field(ge=1)
    chunk_number: int = Field(ge=1)


class CategoryVerification(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    check: Literal["document_category"]
    status: Literal["Verified", "Needs Review"]
    explanation: str = Field(min_length=1)
    document_citation: DocumentCitation | None
    knowledge_citation: KnowledgeCitation | None


def cited_page_text(citation: DocumentCitation, pages: list[dict]) -> str | None:
    if not citation.quote.strip():
        return None

    for page in pages:
        text = page.get("text")
        if page.get("page") == citation.page and isinstance(text, str) and citation.quote in text:
            return text
    return None


def validate_citations(result: CategoryVerification, pages: list[dict], passages: list[dict]) -> None:
    document = result.document_citation
    if document is not None and cited_page_text(document, pages) is None:
        raise ValueError("Document quote was not found on the cited page.")

    knowledge = result.knowledge_citation
    if knowledge is not None:
        citation_found = any(
            passage.get("source_id") == knowledge.source_id
            and passage.get("source_version") == knowledge.source_version
            and passage.get("chunk_number") == knowledge.chunk_number
            for passage in passages
        )
        if not citation_found:
            raise ValueError("Knowledge citation was not among the retrieved passages.")

    if result.status == "Verified" and (document is None or knowledge is None):
        raise ValueError("A verified check requires both citations.")


def find_category_rule(passages: list[dict], chunk_number: int) -> KnowledgeCitation | None:
    for passage in passages:
        if (
            passage.get("source_id") == CATEGORY_RULE_ID
            and passage.get("source_version") == CATEGORY_RULE_VERSION
            and passage.get("chunk_number") == chunk_number
            and str(passage.get("chunk_text") or "").strip()
        ):
            return KnowledgeCitation(
                source_id=CATEGORY_RULE_ID,
                source_version=CATEGORY_RULE_VERSION,
                chunk_number=chunk_number,
            )
    return None


def request_document_citation(
    submitted_type: str, detected_type: str, pages: list[dict], passages: list[dict]
) -> DocumentCitation | None:
    evidence = {
        "submitted_type": submitted_type,
        "detected_type": detected_type,
        "pages": pages,
        "retrieved_passages": passages,
    }
    payload = {
        "model": os.environ["CHAT_MODEL"],
        "stream": False,
        "format": CategoryVerification.model_json_schema(),
        "options": {"temperature": 0},
        "messages": [
            {"role": "system", "content": PROMPT_FILE.read_text(encoding="utf-8")},
            {"role": "user", "content": json.dumps(evidence)},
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
    candidate = CategoryVerification.model_validate_json(reply["message"]["content"])
    return candidate.document_citation


def verify_category(
    submitted_type: str,
    detected_type: str,
    pages: list[dict],
    passages: list[dict],
    classification_citation: DocumentCitation | None = None,
) -> CategoryVerification:
    document = classification_citation
    if document is None and detected_type in KNOWN_CATEGORIES and pages:
        document = request_document_citation(submitted_type, detected_type, pages, passages)

    heading_supported = False
    if document is not None:
        page_text = cited_page_text(document, pages)
        if page_text is not None and detected_type != "Other":
            heading = detected_type.strip().casefold()
            quote_lines = {line.strip().casefold() for line in document.quote.splitlines()}
            page_lines = {line.strip().casefold() for line in page_text.splitlines()}
            heading_supported = heading in quote_lines and heading in page_lines
            if not heading_supported and detected_type == "Language certificate":
                heading_supported = any(
                    re.fullmatch(
                        r"ielts[ \t]+(?:(?:academic|general[ \t]+training)[ \t]+)?"
                        r"overall[ \t]+band(?:[ \t]+score)?[ \t]*:[ \t]*"
                        r"(?:[0-8](?:\.[05])?|9(?:\.0)?)",
                        line,
                    )
                    for line in quote_lines & page_lines
                )
            if not heading_supported and detected_type == "Language certificate":
                ukvi_heading = supported_ielts_ukvi_heading(page_text)
                heading_supported = ukvi_heading is not None and document.quote == ukvi_heading
            if not heading_supported and detected_type == "Transcript":
                heading_supported = document.quote == supported_memo_heading(page_text)

    status = "Needs Review"
    if detected_type not in KNOWN_CATEGORIES or not heading_supported:
        document = None
        rule_chunk = UNCLEAR_CHUNK
        explanation = (
            f"Submitted as {submitted_type}. The available page evidence "
            f"does not establish the detected category ({detected_type})."
        )
    elif submitted_type not in KNOWN_CATEGORIES:
        rule_chunk = None
        explanation = (
            f"The document heading identifies a {detected_type}, "
            "but the submitted category is missing or unrecognized."
        )
    elif submitted_type != detected_type:
        rule_chunk = MISMATCH_CHUNK
        explanation = f"Submitted as {submitted_type}. Detected as {detected_type}."
    else:
        rule_chunk = MATCH_CHUNK
        explanation = (
            f"The submitted category and the cited page evidence "
            f"both identify a {detected_type}."
        )

    knowledge = find_category_rule(passages, rule_chunk) if rule_chunk is not None else None
    if knowledge is None:
        explanation += " No supporting rule was retrieved for this finding."
    elif rule_chunk == MATCH_CHUNK:
        status = "Verified"
        explanation += " This verifies only the category check."
    elif rule_chunk == MISMATCH_CHUNK:
        explanation += " The category mismatch requires reviewer assessment."

    result = CategoryVerification(
        check="document_category", status=status, explanation=explanation,
        document_citation=document, knowledge_citation=knowledge,
    )
    validate_citations(result, pages, passages)
    return result
