import unittest
from studio_ai_lab.cinematic_auto import ocr_boxes

class CinematicTests(unittest.TestCase):
    def test_boxes_filtered(self):
        tsv="level\tleft\ttop\twidth\theight\tconf\ttext\n5\t0\t1\t10\t20\t92\tفاخر\n5\t1\t1\t5\t5\t10\tbad\n"
        self.assertEqual(ocr_boxes(tsv),[(0,1,10,20)])
    def test_unescaped_quote_in_tesseract_does_not_swallow_rows(self):
        from studio_ai_lab.free_auto import parse_ocr
        tsv='level\tpage_num\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n5\t1\t1\t1\t1\t0\t1\t10\t20\t92\t"\n5\t1\t1\t1\t2\t1\t1\t5\t5\t95\tمالح\n'
        self.assertEqual(parse_ocr(tsv)[1]["text"],"مالح")
        self.assertEqual(ocr_boxes(tsv),[(0,1,10,20),(1,1,5,5)])
    def test_cinematic_default_disabled_no_paid_fallback(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from studio_ai_lab.app import create_app
        from studio_ai_lab.config import Settings
        with tempfile.TemporaryDirectory() as tmp, patch.dict("os.environ",{"STUDIO_CINEMATIC_ENABLED":"0"}):
            token="d"*40
            with TestClient(create_app(Settings(data_dir=Path(tmp),api_tokens={"owner":token}))) as c:
                caps=c.get("/health").json()["engines"]
                engine=next(e for e in caps if e["id"]=="cinematic-auto")
                self.assertFalse(engine["configured"]);self.assertFalse(engine["paid_api"])
                head={"Authorization":"Bearer "+token}
                files={"image":("photo.png",b"\x89PNG\r\n\x1a\n"+b"\0"*24,"image/png")}
                r=c.post("/v1/jobs",headers=head,data={"model":"cinematic-auto"},files=files)
                self.assertEqual(r.status_code,202,r.text)
                job=c.get("/v1/jobs/"+r.json()["id"],headers=head).json()
                self.assertEqual(job["status"],"failed")
                self.assertIsNone(job["output_url"])
                self.assertIn("No cloud fallback",job["error"])
