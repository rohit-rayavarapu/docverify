from grade_check import check_grade
from institution_check import check_institution
from knowledge_retrieval import retrieve_chunks
from language_check import check_language
from revocation_check import check_revocation
from transcript_completeness import check_transcript_completeness
from verification_report import build_report
from verifier import DocumentCitation, verify_category


def generate_report(
    submitted_type: str,
    detected_type: str,
    pages: list[dict],
    fields: dict,
    classification_citation: DocumentCitation | None,
    english_required: bool | None,
) -> dict:
    if detected_type == "Unknown":
        category_query = "What should a reviewer do when the detected document type is unknown?"
    elif submitted_type == detected_type:
        category_query = (
            "When the submitted and detected document categories match, "
            "what does the category check establish?"
        )
    else:
        category_query = (
            f"Submitted category: {submitted_type}. Detected category: {detected_type}. "
            "Which document category rule applies?"
        )

    category = verify_category(
        submitted_type=submitted_type,
        detected_type=detected_type,
        pages=pages,
        passages=retrieve_chunks(category_query),
        classification_citation=classification_citation,
    )
    checks = [category.model_dump()]

    if detected_type == "Transcript":
        template_rules = retrieve_chunks(
            "Which fields should a demo academic transcript contain "
            "for the field completeness check?"
        )
        checks.append(check_transcript_completeness(fields, pages, template_rules))

        issuer = (fields.get("issuer") or {}).get("value") or ""
        institution_rules = retrieve_chunks(
            f"Is {issuer} a recognized issuer in the DocVerify demo institution registry?"
        )
        checks.append(check_institution(fields, pages, institution_rules))

        grade = (fields.get("grade") or {}).get("value") or ""
        grade_rules = retrieve_chunks(
            f"{issuer} transcript: which grade band applies to a final grade of {grade}?"
        )
        checks.append(check_grade(fields, pages, grade_rules))

    language_rules = []
    if english_required is True:
        language_rules = retrieve_chunks(
            "For a demo application requiring an English certificate, "
            "what minimum IELTS Academic overall band is accepted?"
        )
    checks.append(check_language(fields, pages, language_rules, english_required=english_required))

    number = (fields.get("document_number") or {}).get("value")
    issuer_name = (fields.get("issuer") or {}).get("value")
    revocation_passages = []
    if number and issuer_name:
        revocation_passages = retrieve_chunks(
            f"Demo registry revocation record. Issuer: {issuer_name}. "
            f"Credential number: {number}. Registry status: Revoked."
        )
    checks.append(check_revocation(fields, pages, revocation_passages))

    return build_report(checks)