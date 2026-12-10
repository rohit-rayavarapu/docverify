from pydantic import ValidationError

from verifier import DocumentCitation, cited_page_text


ISSUER_LABELS = {"issuer", "institution"}
NUMBER_LABELS = {"credential number", "document number", "certificate number"}


def labeled_values(text, labels):
    values = []
    for line in text.splitlines():
        label, separator, value = line.partition(":")
        if separator and label.strip().casefold() in labels and value.strip():
            values.append(value.strip())
    return values


def supported_identifier(fields, pages, field_name, labels, *, ignore_case=False):
    field = fields.get(field_name)
    if not isinstance(field, dict) or not isinstance(field.get("value"), str):
        return None

    value = field["value"].strip()
    if not value:
        return None

    try:
        citation = DocumentCitation(page=field.get("page"), quote=field.get("quote"))
    except ValidationError:
        return None

    page_text = cited_page_text(citation, pages)
    if page_text is None:
        return None

    def normalize(text):
        return text.casefold() if ignore_case else text

    expected = normalize(value)
    quoted = {normalize(v) for v in labeled_values(citation.quote, labels)}
    on_page = {normalize(v) for v in labeled_values(page_text, labels)}
    in_document = {
        normalize(v)
        for page in pages
        if isinstance(page.get("text"), str)
        for v in labeled_values(page["text"], labels)
    }

    # Check the complete value on the original page. A quote cut short
    # inside a longer credential number must not count as an exact match.
    if expected not in quoted or expected not in on_page or in_document != {expected}:
        return None

    return value, citation.model_dump()


def check_revocation(fields, pages, passages):
    result = {
        "check": "credential_revocation",
        "status": "Not Applicable",
        "explanation": "No exact, evidence-supported match to the demo revocation record.",
        "document_citations": {},
        "knowledge_citation": None,
    }

    issuer = supported_identifier(
        fields, pages, "issuer", ISSUER_LABELS, ignore_case=True
    )
    number = supported_identifier(fields, pages, "document_number", NUMBER_LABELS)
    if issuer is None or number is None:
        return result

    issuer_name, issuer_citation = issuer
    credential_number, number_citation = number

    for passage in passages:
        citation_key = (
            passage.get("source_id"),
            passage.get("source_version"),
            passage.get("chunk_number"),
        )
        if citation_key != ("DV-REV-001", 1, 1):
            continue

        text = passage.get("chunk_text") or ""
        record_issuers = [v.casefold() for v in labeled_values(text, {"issuer"})]
        record_numbers = labeled_values(text, {"credential number"})
        record_statuses = labeled_values(text, {"registry status"})

        if (
            record_issuers == [issuer_name.casefold()]
            and record_numbers == [credential_number]
            and record_statuses == ["Revoked"]
        ):
            result.update(
                status="Rejected",
                explanation=(
                    f"The demo registry marks credential {credential_number} "
                    f"from {issuer_name} as revoked."
                ),
                document_citations={
                    "issuer": issuer_citation,
                    "document_number": number_citation,
                },
                knowledge_citation={
                    "source_id": passage["source_id"],
                    "source_version": passage["source_version"],
                    "chunk_number": passage["chunk_number"],
                },
            )
            break

    return result