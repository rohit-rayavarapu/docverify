"""Browser E2E: real applicant upload, reviewer generation, and persisted readback."""

import io
import os
import secrets
import subprocess
import sys
import uuid
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas


BASE = os.environ.get("DOCVERIFY_URL", "http://127.0.0.1:8080").rstrip("/")
REPORT_TIMEOUT = 360_000


def register(context, email, password, name):
    response = context.request.post(
        f"{BASE}/api/register",
        data={"email": email, "password": password, "full_name": name},
    )
    if not response.ok:
        try:
            detail = response.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        if isinstance(detail, list):
            errors = []
            for item in detail:
                if isinstance(item, dict):
                    field = ".".join(str(part) for part in item.get("loc", []))
                    errors.append(f"{field}: {item.get('msg', 'validation error')}")
            reason = "; ".join(errors) or "No field details returned"
        else:
            reason = "No field-level validation details returned"
        raise AssertionError(f"Registration failed for {name}: HTTP {response.status} | {reason}")


def assign_reviewer(email):
    # Test fixture setup, scoped to the unique account just registered.
    code = """
import sys
import psycopg
with psycopg.connect(connect_timeout=10) as db:
    row = db.execute(
        "UPDATE users SET role='Reviewer' WHERE email=%s AND role='Applicant' RETURNING id",
        (sys.stdin.read().strip(),),
    ).fetchone()
    if row is None:
        raise SystemExit("Could not provision synthetic reviewer.")
"""
    subprocess.run(
        ["docker", "compose", "exec", "-T", "backend", "python", "-c", code],
        input=email, text=True, check=True,
    )


def sign_in(context, email, password):
    page = context.new_page()
    page.goto(BASE)
    page.locator("#email").fill(email)
    page.locator("#password").fill(password)
    page.locator("#submit-button").click()
    expect(page.locator("#account-email")).to_have_text(email, timeout=30_000)
    return page


def sample_pdf(run_id):
    stream = io.BytesIO()
    pdf = Canvas(stream)
    for index, line in enumerate([
        "Language certificate",
        "Synthetic browser evaluation document",
        "IELTS Academic for UKVI",
        f"Candidate: Demo Applicant {run_id}",
        "IELTS Academic overall band: 6.5",
    ]):
        pdf.drawString(55, 775 - 25 * index, line)
    pdf.save()
    return stream.getvalue()


def report_response(response, method):
    return (
        response.request.method == method
        and "/api/reviewer/documents/" in response.url
        and response.url.split("?")[0].endswith("/report")
    )


def read_success(response):
    if not response.ok:
        raise AssertionError(f"Report {response.request.method} failed: HTTP {response.status}")
    return response.json()


def run():
    run_id = uuid.uuid4().hex[:12]
    filename = f"browser-e2e-{run_id}.pdf"
    applicant = f"e2e-applicant-{run_id}@example.com"
    reviewer = f"e2e-reviewer-{run_id}@example.com"
    password = secrets.token_urlsafe(24)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        applicant_context = browser.new_context()
        reviewer_context = browser.new_context()
        current_page = None
        try:
            register(applicant_context, applicant, password, "Demo Applicant")
            register(reviewer_context, reviewer, password, "Demo Reviewer")
            assign_reviewer(reviewer)

            current_page = sign_in(applicant_context, applicant, password)
            current_page.locator("#application-title").fill(f"Browser E2E {run_id}")
            category = current_page.locator("#document-type")
            options = category.locator("option").evaluate_all(
                "(nodes) => nodes.map(n => ({value:n.value, label:n.textContent.trim()}))"
            )
            selected = next((o for o in options if "ielts" in o["label"].lower()), None)
            if selected is None:
                raise AssertionError(f"IELTS certificate option missing: {options}")
            category.select_option(value=selected["value"])
            current_page.locator("#pdf-file").set_input_files({
                "name": filename, "mimeType": "application/pdf", "buffer": sample_pdf(run_id),
            })
            current_page.locator("#upload-button").click()
            item = current_page.locator("#document-list li").filter(has_text=filename)
            expect(item).to_contain_text("Pending", timeout=45_000)
            print("PASS: applicant uploaded the PDF and saw Pending.", flush=True)

            current_page = sign_in(reviewer_context, reviewer, password)
            queue_item = current_page.locator("#review-queue li").filter(has_text=filename)
            view = queue_item.get_by_role("button", name="View report", exact=False)
            expect(view).to_be_visible(timeout=45_000)

            with current_page.expect_response(lambda r: report_response(r, "GET")) as first:
                view.click()
            if read_success(first.value) is not None:
                raise AssertionError("A fresh upload unexpectedly had a saved report.")

            dialog = current_page.get_by_role("dialog")
            with current_page.expect_response(
                lambda r: report_response(r, "POST"), timeout=REPORT_TIMEOUT
            ) as generated:
                dialog.get_by_role("button", name="Generate report").click()
            saved = read_success(generated.value)
            status = saved["report"]["overall_status"]
            if status not in {"Verified", "Needs Review"}:
                raise AssertionError(f"Unexpected result for the synthetic certificate: {status}")
            expect(dialog).to_contain_text(filename)
            expect(dialog).to_contain_text(status)
            language = dialog.get_by_role("button", name="English language requirement", exact=False)
            language.click()
            expect(dialog).to_contain_text("6.5")
            expect(dialog).to_contain_text("page 1", ignore_case=True)
            print(f"PASS: reviewer generated {status} and saw the page-1 band of 6.5.", flush=True)

            dialog.get_by_role("button", name="Close", exact=True).click()
            with current_page.expect_response(lambda r: report_response(r, "GET")) as reopened:
                view.click()
            again = read_success(reopened.value)
            if (not saved.get("generated_at") or
                    again["generated_at"] != saved["generated_at"] or
                    again["report"] != saved["report"]):
                raise AssertionError("Reopened report differs from the generated report.")
            expect(current_page.get_by_role("dialog")).to_contain_text(status)
            print("PASS: reopening returned the same saved report and timestamp.", flush=True)
        except Exception:
            if current_page is not None:
                path = Path("test-results/browser-e2e-failure.png")
                path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    current_page.screenshot(path=str(path), timeout=5000)
                    print(f"Failure screenshot: {path}", file=sys.stderr)
                except Exception:
                    pass
            raise
        finally:
            browser.close()


if __name__ == "__main__":
    run()
