import unittest

from identification.confidence import classify_confidence, decide_match


def candidate(name, score, value="500", unit="mg", complete="true", form="tablet"):
    return {
        "product_id": name,
        "product_name": name,
        "match_confidence": score,
        "dosage_form": form,
        "composition_complete": complete,
        "api_composition": [
            {"api_name": "Metformin", "strength": {"value": value, "unit": unit}}
        ],
    }


class ConfidenceTests(unittest.TestCase):
    def test_similarity_score_bands(self):
        cases = [
            (None, "unmatched"),
            (0.0, "unmatched"),
            (0.49, "unmatched"),
            (0.50, "low"),
            (0.64, "low"),
            (0.65, "medium"),
            (0.84, "medium"),
            (0.85, "high"),
            (1.0, "high"),
            (85, "high"),  # Raw RapidFuzz scores are accepted too.
        ]
        for score, expected in cases:
            with self.subTest(score=score):
                self.assertEqual(classify_confidence(score), expected)

    def test_no_match_and_low_score_are_rejected(self):
        self.assertEqual(decide_match([])["status"], "rejected")
        result = decide_match([candidate("Weak candidate", 0.55)], "Metformin 500 mg tablet")
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["confidence_category"], "low")

    def test_high_unambiguous_match_is_accepted_when_checks_agree(self):
        result = decide_match(
            [candidate("Metformin 500mg Tablet", 0.95)],
            "Metformin 500 mg tablet",
        )
        self.assertEqual(result["status"], "accepted")
        self.assertEqual(result["attribute_checks"], {
            "strength_match": True,
            "dosage_form_match": True,
            "api_composition_match": True,
        })

    def test_strength_resolves_close_name_scores(self):
        result = decide_match(
            [
                candidate("Metformin 1000mg Tablet", 0.96, value="1000"),
                candidate("Metformin 500mg Tablet", 0.95, value="500"),
            ],
            "Metformin 500 mg tablet",
        )
        self.assertTrue(result["ambiguous"])
        self.assertTrue(result["ambiguity_resolved_by_attributes"])
        self.assertEqual(result["selected_index"], 1)
        self.assertEqual(result["status"], "accepted")

    def test_incomplete_catalog_composition_requires_review(self):
        result = decide_match(
            [candidate("Metformin 500mg Tablet", 0.95, complete="unknown")],
            "Metformin 500 mg tablet",
        )
        self.assertEqual(result["status"], "manual_review")

    def test_close_scores_without_attribute_winner_require_review(self):
        result = decide_match(
            [
                candidate("Metformin 500mg Tablet", 0.95),
                candidate("Metformin 500mg Tablet alt", 0.94),
            ],
            "",
        )
        self.assertTrue(result["ambiguous"])
        self.assertFalse(result["ambiguity_resolved_by_attributes"])
        self.assertEqual(result["status"], "manual_review")

    def test_conflicting_dosage_form_requires_review(self):
        result = decide_match(
            [candidate("Metformin 500mg Capsule", 0.95, form="capsule")],
            "Metformin 500 mg tablet",
        )
        self.assertEqual(result["attribute_checks"]["dosage_form_match"], False)
        self.assertEqual(result["status"], "manual_review")


if __name__ == "__main__":
    unittest.main()
