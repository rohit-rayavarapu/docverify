import re

from pydantic import ValidationError

from verifier import DocumentCitation, KnowledgeCitation, cited_page_text


REQUIRED_FIELDS = ("applicant_name", "issuer", "grade")


def check_transcript_completeness(fields, pages, passages):
    citations = {}
    unsupported_fields = []

    for name in REQUIRED_FIELDS:
        field = fields.get(name)
        if not isinstance(field, dict):
            unsupported_fields.append(name)
            continue

        value = field.get("value")
        if not isinstance(value, str) or not value.strip():
            unsupported_fields.append(name)
            continue

        try:
            citation = DocumentCitation(page=field.get("page"), quote=field.get("quote"))
        except ValidationError:
            unsupported_fields.append(name)
            continue

        # Match the complete value so “2/100” cannot match inside “82/100”.
        value_pattern = rf"(?<!\w){re.escape(value.strip())}(?!\w)"
        if cited_page_text(citation, pages) is None or not re.search(
            value_pattern, citation.quote
        ):
            unsupported_fields.append(name)
            continue

        citations[name] = citation.model_dump()

    rule = next(
        (
            passage for passage in passages
            if passage.get("source_id") == "DV-TPL-001"
            and passage.get("source_version") == 1
            and passage.get("chunk_number") == 1
            and (passage.get("chunk_text") or "").strip()
        ),
        None,
    )

    knowledge_citation = None
    if rule is not None:
        knowledge_citation = KnowledgeCitation(
            source_id=rule["source_id"],
            source_version=rule["source_version"],
            chunk_number=rule["chunk_number"],
        ).model_dump()

    if unsupported_fields:
        explanation = "Missing or unsupported fields: " + ", ".join(unsupported_fields) + "."
    else:
        explanation = "The applicant name, issuer, and grade each have page evidence."

    if knowledge_citation is None:
        explanation += " The transcript completeness rule was not retrieved."

    return {
        "check": "transcript_completeness",
        "status": "Needs Review" if unsupported_fields or rule is None else "Verified",
        "explanation": explanation,
        "unsupported_fields": unsupported_fields,
        "document_citations": citations,
        "knowledge_citation": knowledge_citation,
    }