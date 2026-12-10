import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict, Field


REPORT_PROMPT = Path(__file__).parent / "prompts" / "v1" / "report.txt"


class ReportSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    summary: str = Field(min_length=1)


def summarize_checks(checks: list[dict]) -> dict:
    applicable = []

    for check in checks:
        status = check["status"]
        if status == "Not Applicable":
            continue
        if status not in {"Verified", "Needs Review", "Rejected"}:
            raise ValueError(f"Unknown check status: {status!r}")
        applicable.append(check)

    statuses = {check["status"] for check in applicable}
    if "Rejected" in statuses:
        overall_status = "Rejected"
    elif not applicable or "Needs Review" in statuses:
        overall_status = "Needs Review"
    else:
        overall_status = "Verified"

    supported = 0
    for check in applicable:
        document_evidence = (
            check.get("document_citation") or check.get("document_citations")
        )
        if document_evidence and check.get("knowledge_citation"):
            supported += 1

    total = len(applicable)
    return {
        "overall_status": overall_status,
        "confidence_score": round(100 * supported / total) if total else 0,
        "supported_checks": supported,
        "applicable_checks": total,
    }


def build_report(checks: list[dict]) -> dict:
    totals = summarize_checks(checks)
    status = totals["overall_status"]
    findings = [check for check in checks if check["status"] != "Not Applicable"]

    # Keep every original check and its citations available to the reviewer.
    report = {**totals, "summary": f"{status}.", "checks": checks}
    if not findings:
        return report

    # Start with a finding that explains the overall status.
    ordered = sorted(findings, key=lambda check: check["status"] != status)
    explanations = list(dict.fromkeys(check["explanation"] for check in ordered))
    primary = {
        check["explanation"] for check in ordered if check["status"] == status
    }
    prefix = f"{status}."

    # This summary remains usable if Ollama is unavailable or changes a finding.
    report["summary"] = " ".join([prefix, *explanations[:2]])

    allowed_summaries = {f"{prefix} {first}" for first in primary}
    allowed_summaries.update(
        f"{prefix} {first} {second}"
        for first in primary
        for second in explanations
        if first != second
    )

    payload = {
        "model": os.environ["CHAT_MODEL"],
        "stream": False,
        "format": ReportSummary.model_json_schema(),
        "options": {"temperature": 0},
        "messages": [
            {
                "role": "system",
                "content": REPORT_PROMPT.read_text(encoding="utf-8"),
            },
            {
                "role": "user",
                "content": json.dumps({
                    "overall_status": status,
                    "findings": [
                        {
                            "status": check["status"],
                            "explanation": check["explanation"],
                        }
                        for check in ordered
                    ],
                }),
            },
        ],
    }

    request = Request(
        os.environ["OLLAMA_URL"].rstrip("/") + "/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=90) as response:
            reply = json.load(response)

        candidate = ReportSummary.model_validate_json(reply["message"]["content"])
        summary = candidate.summary.strip()
        if summary in allowed_summaries:
            report["summary"] = summary
    except (URLError, TimeoutError, KeyError, TypeError, ValueError):
        return report

    return report