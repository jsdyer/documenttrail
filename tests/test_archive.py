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

    def test_only_a_verified_same_cycle_crtc_check_can_cover_a_blocked_retry(self):
        source = dict(
            url="https://crtc.gc.ca/eng/internet/code.htm", kind="HTML", expect="code"
        )
        saved = dict(
            **source, checked="2026-12-08T09:41:00Z", versions=[dict(date="old")]
        )
        denied = c.HTTPError(source["url"], 403, "Forbidden", None, None)
        test = lambda at: c.current_crtc_check(
            source, saved, denied, c.datetime.fromisoformat(at)
        )
        self.assertTrue(test("2026-12-09T09:40:59Z"))
        self.assertFalse(test("2026-12-09T09:41:00Z"))
        self.assertFalse(test("2026-12-08T09:40:59Z"))
        saved["error"] = "Unresolved"
        self.assertFalse(test("2026-12-08T18:00:00Z"))
        saved.pop("error")
        source["expect"] = "different"
        self.assertFalse(test("2026-12-08T18:00:00Z"))

    def test_blocked_retry_keeps_source_and_complete_times(self):
        source = dict(
            url="https://crtc.gc.ca/eng/internet/code.htm", kind="HTML", expect="code"
        )
        checked = "2026-12-08T14:00:00Z"
        at = c.datetime.fromisoformat("2026-12-08T16:00:00Z")
        original = dict(**source, checked=checked, versions=[dict(date="old")])
        denied = c.HTTPError(source["url"], 403, "Forbidden", None, None)
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            c, "DATA", pathlib.Path(tmp)
        ), patch.object(c, "sources", dict(code=source)), patch.object(
            c, "datetime"
        ) as clock, patch.dict(
            c.os.environ, {"GITHUB_OUTPUT": ""}
        ), patch(
            "archive.DATA", pathlib.Path(tmp)
        ), patch(
            "urllib.request.urlopen", side_effect=denied
        ):
            clock.now.return_value = at
            from datetime import datetime

            clock.fromisoformat.side_effect = datetime.fromisoformat
            path = c.DATA / "status.json"
            c.save(path, dict(checked_at=checked, documents=dict(code=original)))
            c.collect()
            s = c.read(path)
            self.assertEqual(
                (s["checked_at"], s["documents"]["code"]["checked"]), (checked, checked)
            )
            self.assertIn("403", s["documents"]["code"]["retry_note"])
            clock.now.return_value = at + c.timedelta(days=1)
            # Check the simulated warning without emitting a live Actions annotation.
            with patch("builtins.print") as log:
                c.collect()
            self.assertIn("::warning::", log.call_args.args[0])
            self.assertTrue(c.read(path)["errors"])
