import re
from decimal import Decimal

from verifier import DocumentCitation, cited_page_text


def field_citation(field, pages):
    if not isinstance(field, dict):
        return None

    page = field.get("page")
    quote = field.get("quote")
    if type(page) is not int or page < 1 or not isinstance(quote, str) or not quote.strip():
        return None

    citation = DocumentCitation(page=page, quote=quote)
    return citation if cited_page_text(citation, pages) is not None else None


def check_grade(fields, pages, passages):
    result = {
        "check": "grade_conversion",
        "status": "Needs Review",
        "converted_grade": None,
        "explanation": "",
        "document_citations": {},
        "knowledge_citation": None,
    }

    issuer = fields.get("issuer")
    issuer_citation = field_citation(issuer, pages)
    college = "Northbridge Demo College"
    if (
        issuer_citation is None
        or str(issuer.get("value", "")).strip().casefold() != college.casefold()
        or not re.search(
            r"(?im)^[ \t]*(?:(?:institution|issuer):[ \t]*)?"
            r"Northbridge Demo College[ \t]*\r?$",
            issuer_citation.quote,
        )
    ):
        result["explanation"] = "The issuer evidence does not establish that the Northbridge scale applies."
        return result

    result["document_citations"]["issuer"] = issuer_citation.model_dump()

    grade = fields.get("grade")
    grade_citation = field_citation(grade, pages)
    raw = grade.get("value") if isinstance(grade, dict) else None
    if grade_citation is None or not isinstance(raw, str):
        result["explanation"] = "The original grade or its page evidence is missing."
        return result

    raw = raw.strip()
    score_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:/\s*100|%)", raw)
    # A complete score match prevents "2/100" from matching inside "82/100".
    quoted_score = re.search(
        rf"(?<![\w.+/-]){re.escape(raw)}(?![\w./%])", grade_citation.quote
    )
    if not score_match or not quoted_score:
        result["explanation"] = "The cited grade must show the original score out of 100 or as a percentage."
        return result

    score = Decimal(score_match.group(1))
    result["document_citations"]["grade"] = grade_citation.model_dump()
    if not 0 <= score <= 100:
        result["explanation"] = "The score falls outside the Northbridge scale of 0 through 100."
        return result

    for passage in passages:
        if (
            passage.get("source_id"),
            passage.get("source_version"),
            passage.get("chunk_number"),
        ) != ("DV-GRADE-001", 1, 2):
            continue

        # Read the bounds and letter directly from each retrieved table row.
        for line in passage["chunk_text"].splitlines():
            row = re.fullmatch(
                r"\|\s*(\d+)\s+(through|to below)\s+(\d+)\s*\|\s*([A-F])\s*\|",
                line.strip(),
            )
            if row is None:
                continue

            lower, wording, upper, letter = row.groups()
            within_upper = score <= int(upper) if wording == "through" else score < int(upper)
            if int(lower) <= score and within_upper:
                result.update(
                    status="Verified",
                    converted_grade=letter,
                    explanation=f"The Northbridge demo scale converts {raw} to {letter}.",
                    knowledge_citation={
                        "source_id": passage["source_id"],
                        "source_version": passage["source_version"],
                        "chunk_number": passage["chunk_number"],
                    },
                )
                return result

    result["explanation"] = "No applicable grade band was found in the retrieved Northbridge table."
    return result