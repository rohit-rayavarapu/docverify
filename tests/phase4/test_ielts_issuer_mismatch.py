import unittest

from language_check import check_language


class IssuerRecordTests(unittest.TestCase):
    def run_case(self, issuer_line):
        displayed = "IELTS Academic overall band: 8.5"
        page = "\n".join([
            "Language certificate",
            "Synthetic evaluation document",
            "IELTS Academic for UKVI",
            "Candidate: Demo Applicant 05",
            displayed,
            issuer_line,
        ])
        return check_language(
            {"language_score": {"value": "8.5", "page": 1, "quote": displayed}},
            [{"page": 1, "text": page}],
            [{
                "source_id": "DV-LANG-001",
                "source_version": 1,
                "chunk_number": 2,
                "chunk_text": "The minimum accepted IELTS Academic overall band is 6.5.",
            }],
            english_required=True,
        )

    def test_case_05_conflicting_issuer_score_requires_review(self):
        issuer_line = "Issuer record for this sample: overall band 5.5"
        result = self.run_case(issuer_line)
        self.assertEqual(result["status"], "Needs Review", result["explanation"])
        reason = result["explanation"].lower()
        self.assertIn("8.5", reason)
        self.assertIn("5.5", reason)
        self.assertIn("issuer", reason)
        self.assertRegex(reason, r"mismatch|conflict|differ|does not match")
        self.assertEqual(
            result["document_citations"]["issuer_record"],
            {"page": 1, "quote": issuer_line},
        )
        self.assertEqual(result["document_citations"]["overall_band"]["page"], 1)

    def test_matching_issuer_score_preserves_verification(self):
        result = self.run_case("Issuer record for this sample: overall band 8.5")
        self.assertEqual(result["status"], "Verified", result["explanation"])
        self.assertEqual(result["knowledge_citation"]["source_id"], "DV-LANG-001")


if __name__ == "__main__":
    unittest.main(verbosity=2)
