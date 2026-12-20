import unittest

from language_check import check_language


class IeltsSingleLineRegressionTests(unittest.TestCase):
    def check_case(self, score, expected_status, comparison):
        score_line = f"IELTS Academic overall band: {score}"
        page_text = "\n".join([
            "Language certificate",
            "Synthetic evaluation document",
            "IELTS Academic for UKVI",
            score_line,
        ])
        fields = {
            "language_score": {"value": score, "page": 1, "quote": score_line}
        }
        policy = {
            "source_id": "DV-LANG-001",
            "source_version": 1,
            "chunk_number": 2,
            "chunk_text": "The minimum accepted IELTS Academic overall band is 6.5.",
        }

        result = check_language(
            fields,
            [{"page": 1, "text": page_text}],
            [policy],
            english_required=True,
        )

        self.assertEqual(result["status"], expected_status, result["explanation"])
        self.assertRegex(result["explanation"].lower(), comparison)
        self.assertEqual(
            result["knowledge_citation"],
            {"source_id": "DV-LANG-001", "source_version": 1, "chunk_number": 2},
        )

        citations = result["document_citations"]
        self.assertEqual(citations["overall_band"], {"page": 1, "quote": score_line})
        test_name = citations["test_name"]
        self.assertEqual(test_name["page"], 1)
        self.assertIn("IELTS Academic", test_name["quote"])
        self.assertIn(test_name["quote"], page_text)

    def test_case_01_band_6_5_meets_minimum(self):
        self.check_case("6.5", "Verified", r"6\.5\s+meets\b.*?\b6\.5\b")

    def test_case_06_band_5_5_is_below_minimum(self):
        self.check_case("5.5", "Needs Review", r"5\.5\s+is below\b.*?\b6\.5\b")


if __name__ == "__main__":
    unittest.main(verbosity=2)
