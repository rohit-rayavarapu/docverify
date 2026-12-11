import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ai-service"))
import classifier
from verifier import DocumentCitation, verify_category


class MarksMemoTests(unittest.TestCase):
    pages = [
        {"page": 1, "text": "Course results\nMathematics 82"},
        {"page": 2, "text": "(MEMORANDUM OF MARKS  Memo No. 123\nSubject | Total\nMathematics 82"},
        {"page": 3, "text": "MEMORANDUM OF MARKS\nSubject list"},
    ]
    rules = [dict(source_id="DV-RULE-001", source_version=1, chunk_number=n, chunk_text="Demo rule")
             for n in (1, 2, 3)]

    def classify(self, pages, kind, quote):
        content = json.dumps(dict(document_type=kind, page=1, quote=quote))
        reply = io.BytesIO(json.dumps({"message": {"content": content}}).encode())
        with (patch.dict("os.environ", OLLAMA_URL="http://localhost", CHAT_MODEL="test"),
              patch.object(classifier, "PROMPT_FILE") as prompt,
              patch.object(classifier, "urlopen", return_value=reply)):
            prompt.read_text.return_value = "synthetic test"
            return classifier.classify_document(pages)

    def test_select_and_verify(self):
        result = self.classify(self.pages, "Transcript", "Invented model quotation")
        self.assertEqual((result.page, result.quote), (2, "MEMORANDUM OF MARKS"))
        cite = DocumentCitation(page=result.page, quote=result.quote)
        for submitted, rules, status in [
            ("Transcript", self.rules, "Verified"),
            ("Degree certificate", self.rules, "Needs Review"),
            ("Transcript", [], "Needs Review"),
        ]:
            self.assertEqual(verify_category(submitted, "Transcript", self.pages, rules, cite).status, status)

    def test_serial_prefix_with_unknown_model_reply(self):
        pages = [self.pages[0], {"page": 2, "text":
            "X1234567 MEMORANDUM OF MARKS ~~\nSUBJECT | TOTAL\nExample 82"}]
        result = self.classify(pages, "Unknown", "")
        self.assertEqual((result.document_type, result.page, result.quote),
                         ("Transcript", 2, "MEMORANDUM OF MARKS"))
        cite = DocumentCitation(page=result.page, quote=result.quote)
        self.assertEqual(verify_category("Transcript", "Transcript", pages, self.rules, cite).status,
                         "Verified")

    def test_request_or_weak_page(self):
        for text in ["Please provide a memorandum of marks.\nSubject and grades required.",
                     "Memorandum of marks required for admission\nSubjects and marks",
                     self.pages[2]["text"]]:
            pages = [{"page": 1, "text": text}]
            cite = DocumentCitation(page=1, quote=text.splitlines()[0])
            self.assertEqual(verify_category("Transcript", "Transcript", pages, self.rules, cite).status,
                             "Needs Review")
            self.assertEqual(self.classify(pages, "Transcript", "untraceable").document_type, "Unknown")

    def test_degree_and_empty_page(self):
        pages = [{"page": 1, "text": "Degree certificate\nAwarded by Demo College"}]
        result = self.classify(pages, "Degree certificate", "Degree certificate")
        self.assertEqual(result.document_type, "Degree certificate")
        self.assertEqual(classifier.classify_document([{"page": 1, "text": " "}]).document_type, "Unknown")


if __name__ == "__main__":
    unittest.main()
