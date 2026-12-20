import re
from decimal import Decimal

from verifier import DocumentCitation, cited_page_text


def check_language(fields, pages, passages, *, english_required: bool | None):
    result = {
        "check": "english_language_requirement",
        "status": "Needs Review",
        "explanation": "",
        "document_citations": {},
        "knowledge_citation": None,
    }

    if english_required is False:
        result.update(
            status="Not Applicable",
            explanation="This application does not require an English certificate.",
        )
        return result

    if english_required is None:
        result["explanation"] = "The application's English requirement is unknown."
        return result

    field = fields.get("language_score")
    if not isinstance(field, dict):
        result["explanation"] = "No supported overall language score was extracted."
        return result

    page_number = field.get("page")
    quote = field.get("quote")
    if (
        type(page_number) is not int
        or page_number < 1
        or not isinstance(quote, str)
        or not quote.strip()
    ):
        result["explanation"] = "The extracted language score lacks a page citation."
        return result

    citation = DocumentCitation(page=page_number, quote=quote)
    page_text = cited_page_text(citation, pages)
    if page_text is None:
        result["explanation"] = "The score quote could not be located on its cited page."
        return result

    # Accept an explicitly labeled overall band from the cited passage.
    # A component score such as “Reading: 7.0” cannot establish the overall band.
    overall = re.search(
        r"(?im)^[ \t]*(?:IELTS[ \t]+Academic[ \t]+)?overall[ \t]+band(?:[ \t]+score)?[ \t]*:[ \t]*"
        r"([0-9](?:\.[05])?)[ \t]*\r?$",
        quote,
    )
    test_name = re.search(
        r"(?im)^[ \t]*(?:test(?:[ \t]+type)?[ \t]*:[ \t]*)?"
        r"IELTS Academic(?:[ \t]+for[ \t]+UKVI)?[ \t]*\r?$",
        page_text,
    )
    cited_score = overall.group(1) if overall is not None else None
    if cited_score is None and test_name is not None:
        # Use the same Overall-column reader as field extraction. Accept only
        # a whole, cited results table; a skill score alone is insufficient.
        lines = [" ".join(line.lower().split()) for line in quote.splitlines() if line.strip()]
        if lines[:2] == [
            "test results overall",
            "listening reading writing speaking band score",
        ]:
            from types import SimpleNamespace
            from field_extractor import resolve_ielts_overall_band

            parsed = SimpleNamespace(grade=None, language_score=None)
            resolve_ielts_overall_band({page_number: quote}, parsed)
            evidence = parsed.language_score
            if evidence is not None and evidence.quote == quote:
                cited_score = evidence.value

    if cited_score is None or test_name is None:
        result["explanation"] = "The evidence must identify IELTS Academic and an overall band."
        return result

    raw_score = str(field.get("value", "")).strip()
    if not re.fullmatch(r"[0-9](?:\.[05])?", raw_score):
        result["explanation"] = "The extracted band is unclear."
        return result

    score = Decimal(raw_score)
    if score > 9 or score != Decimal(cited_score):
        result["explanation"] = "The extracted band is invalid or differs from its citation."
        return result

    result["document_citations"] = {
        "test_name": {"page": page_number, "quote": test_name.group().strip()},
        "overall_band": citation.model_dump(),
    }

    # The demo fixture explicitly labels an issuer-record score on the cited page.
    # Preserve the original line as evidence if it contradicts the displayed band.
    for issuer_line in page_text.splitlines():
        issuer_match = re.fullmatch(
            r"Issuer record for this sample:\s*overall\s+band\s*:?\s*"
            r"(?P<band>[0-8](?:\.[05])?|9(?:\.0)?)",
            issuer_line.strip(), re.IGNORECASE,
        )
        if issuer_match is None:
            continue
        issuer_band = Decimal(issuer_match.group("band"))
        if issuer_band != score:
            result["document_citations"]["issuer_record"] = {
                "page": page_number, "quote": issuer_line,
            }
            result["status"] = "Needs Review"
            result["explanation"] = (
                f"The displayed IELTS overall band of {score} conflicts with the "
                f"issuer-record band of {issuer_band} on page {page_number}. "
                "Reviewer assessment is required."
            )
            return result

    rule = next(
        (
            p for p in passages
            if (p.get("source_id"), p.get("source_version"), p.get("chunk_number"))
            == ("DV-LANG-001", 1, 2)
        ),
        None,
    )
    threshold = re.search(
        r"The minimum accepted IELTS Academic overall band is ([0-9](?:\.[05])?)\.",
        rule["chunk_text"] if rule else "",
    )
    if threshold is None:
        result["explanation"] = "The retrieved passages do not establish the minimum band."
        return result

    minimum = Decimal(threshold.group(1))
    result["knowledge_citation"] = {
        "source_id": rule["source_id"],
        "source_version": rule["source_version"],
        "chunk_number": rule["chunk_number"],
    }
    if score >= minimum:
        result.update(
            status="Verified",
            explanation=f"The IELTS Academic overall band of {score} meets the demo minimum of {minimum}.",
        )
    else:
        result["explanation"] = (
            f"The overall band of {score} is below the demo minimum of {minimum}. "
            "Reviewer assessment is required."
        )

    return result