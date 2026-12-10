from pydantic import ValidationError

from verifier import DocumentCitation, KnowledgeCitation, cited_page_text


def check_institution(fields, pages, passages):
    result = {
        "check": "institution_recognition",
        "status": "Needs Review",
        "explanation": "The issuer is missing or lacks supporting page evidence.",
        "document_citation": None,
        "knowledge_citation": None,
    }

    issuer = fields.get("issuer")
    if not isinstance(issuer, dict):
        return result

    name = issuer.get("value")
    if not isinstance(name, str) or not name.strip():
        return result
    name = name.strip()

    try:
        citation = DocumentCitation(page=issuer.get("page"), quote=issuer.get("quote"))
    except ValidationError:
        return result

    if cited_page_text(citation, pages) is None:
        return result

    # Accept a standalone issuer name or a complete labeled line.
    # This prevents a shorter college name from matching part of a longer one.
    quoted_names = []
    for line in citation.quote.splitlines():
        label, separator, value = line.partition(":")
        if separator and label.strip().casefold() in {"institution", "issuer"}:
            quoted_names.append(value.strip().casefold())
        else:
            quoted_names.append(line.strip().casefold())

    if name.casefold() not in quoted_names:
        return result

    result["document_citation"] = citation.model_dump()
    result["explanation"] = f"No matching recognition entry was retrieved for {name}."

    for passage in passages:
        if not passage["source_path"].startswith("institutions/"):
            continue

        record = {}
        for line in passage["chunk_text"].splitlines():
            label, separator, value = line.partition(":")
            if separator:
                record[label.strip().casefold()] = value.strip().casefold()

        if record.get("institution name") != name.casefold():
            continue
        if record.get("demo recognition status") != "recognized":
            continue

        result["status"] = "Verified"
        result["explanation"] = f"{name} is listed as recognized in the demo registry."
        result["knowledge_citation"] = KnowledgeCitation(
            source_id=passage["source_id"],
            source_version=passage["source_version"],
            chunk_number=passage["chunk_number"],
        ).model_dump()
        break

    return result