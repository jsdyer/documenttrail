import sys, pathlib, unittest, tempfile
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import collect as c


class Text(unittest.TestCase):
    def test_hash(self):
        for d in c.read(c.DATA / "status.json")["documents"].values():
            times = [v["date"] for v in d["versions"]]
            self.assertEqual(times, sorted(times))
            for v in d["versions"]:
                self.assertEqual(
                    c.sha(c.read(c.DATA / v["file"])["text"]), v["text_sha256"]
                )

    def test_reversion(self):
        v = []
        with tempfile.TemporaryDirectory() as t, patch.object(
            c, "DATA", pathlib.Path(t)
        ):
            for i, x in enumerate("aaba"):
                c.record(
                    "demo", dict(kind="Markdown"), v, x.encode() * 160, "url", str(i)
                )
            self.assertEqual([i["date"] for i in v], ["0", "2", "3"])
        with self.assertRaises(ValueError):
            c.extract(b"<main>Error</main>", "HTML", "privacy")

    def test_pdf_pages_and_byte_only_changes(self):
        versions = []
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            c, "DATA", pathlib.Path(tmp)
        ), patch.object(c, "pages", return_value=["Words " * 60, "", "Appendix"]):
            for i, raw in enumerate([b"%PDF-first", b"%PDF-second", b"%PDF-second"]):
                c.record(
                    "guide",
                    dict(kind="PDF"),
                    versions,
                    raw,
                    "https://example.org/guide",
                    str(i),
                )
            self.assertEqual(len(versions), 1)
            v = versions[0]
            self.assertEqual(v["empty_pages"], [2])
            self.assertEqual(len(v["byte_changes"]), 1)
            self.assertEqual(c.read(c.DATA / v["page_file"])["pages"][2], "Appendix")
