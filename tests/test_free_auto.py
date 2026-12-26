import unittest
from studio_ai_lab.free_auto import storyboard, compare_words, parse_ocr, speech_quality

class FreeAutoTest(unittest.TestCase):
    def test_confident_product_and_domain(self):
        lines = [{"text": "قباب فاخر طعم من تراثنا maleh.vip 90", "words": [
            {"text": "قباب", "confidence": 92}, {"text": "تراثنا", "confidence": 92},
            {"text": "maleh.vip", "confidence": 91}, {"text": "90", "confidence": 93}]}]
        plan = storyboard(lines)
        self.assertIn("مالح فاخر من الآخر", plan["script"])
        self.assertNotIn("90", plan["script"])
        self.assertFalse(plan["price_spoken"])

    def test_no_invented_brand(self):
        plan = storyboard([{"text":"maleh.vip", "words":[{"text":"maleh.vip","confidence":20}]}])
        self.assertIsNone(plan["brand"])
        self.assertIsNone(plan["product"])

    def test_missing_product_word_fails_even_with_good_average(self):
        plan={"script":"هلا والله شوفوا وياي مالح فاخر من الآخر طعم من تراثنا", "brand":"فاخر من الآخر", "product":"المالح"}
        bad=speech_quality(plan, "هلا والله شوفوا وياي ملح فاخر من الآخر طعم من تراثنا")
        self.assertFalse(bad["automatic_gate_passed"])
        self.assertIn("مالح", bad["missing_critical_terms"])
        self.assertTrue(speech_quality(plan,plan["script"])["automatic_gate_passed"])

    def test_arabic_matching(self):
        self.assertTrue(compare_words("هلا والله ويّاي", "هلا والله وياي")["automatic_transcription_matches"])
        self.assertFalse(compare_words("هلا والله", "مرحبا")["automatic_transcription_matches"])

class FreeAutoApiTest(unittest.TestCase):
    def test_image_only_and_unconfigured_no_fallback(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from studio_ai_lab.app import create_app
        from studio_ai_lab.config import Settings
        token = "a" * 40
        files = {"image": ("poster.png", b"\x89PNG\r\n\x1a\n" + b"\0"*24, "image/png")}
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ", {"STUDIO_FREE_AUTO_ENABLED":"0"}):
            with TestClient(create_app(Settings(data_dir=Path(tmp), api_tokens={"owner":token}))) as c:
                headers={"Authorization":"Bearer "+token}
                cap = next(x for x in c.get("/health").json()["engines"] if x["id"] == "free-auto")
                self.assertFalse(cap["configured"])
                self.assertFalse(cap["paid_api"])
                r = c.post("/v1/jobs", headers=headers, data={"model":"free-auto"}, files=files)
                self.assertEqual(r.status_code, 202, r.text)
                self.assertTrue(r.json()["review_required"])
                job = c.get("/v1/jobs/"+r.json()["id"], headers=headers).json()
                self.assertEqual(job["status"],"failed")
                self.assertIsNone(job["output_url"])
                self.assertIn("No cloud fallback",job["error"])
                r = c.post("/v1/jobs", headers=headers, data={"model":"free-auto", "scene":"not allowed"}, files=files)
                self.assertEqual(r.status_code,422)
