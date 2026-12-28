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

    def test_targeted_retry_does_not_redate_other_documents_or_a_full_check(self):
        from unittest.mock import MagicMock
        source = dict(url="https://crtc.gc.ca/eng/internet/code.htm", kind="HTML", expect="code")
        other = dict(source, url="https://www.canada.ca/example")
        checked = "2026-12-08T10:00:00Z"
        denied = dict(checked=checked, versions=[dict(date="old", text_sha256="old")],
                      error="HTTP Error 403: Forbidden")
        snapshot = dict(checked_at=checked, attempted=checked,
                        documents=dict(code={**source, **denied}, other={**other, **denied},
                                       healthy=dict(**source, checked=checked, versions=[])))
        response = MagicMock()
        response.__enter__.return_value = response
        response.geturl.return_value = source["url"]
        response.read.return_value = b"<main><h1>Code</h1>" + b"x"*200 + b"</main>"
        with tempfile.TemporaryDirectory() as tmp, patch.object(c,"DATA",pathlib.Path(tmp)), \
                patch.object(c,"sources",dict(code=source,other=other,healthy=source)), \
                patch("urllib.request.urlopen",return_value=response) as fetch:
            path = c.DATA/"status.json"
            c.save(path,snapshot)
            with self.assertRaises(ValueError):
                c.collect(c.DATA, retry_crtc=True)
            c.collect(retry_crtc=True)
            fetch.assert_called_once()
            saved = c.read(path)
            self.assertEqual(saved["documents"]["other"],snapshot["documents"]["other"])
            self.assertEqual(saved["documents"]["healthy"],snapshot["documents"]["healthy"])
            self.assertEqual(saved["checked_at"],checked)
            self.assertEqual(saved["attempted"],checked)
            self.assertEqual(saved["crtc_recheck"]["documents"],["code"])
            self.assertEqual(len(saved["documents"]["code"]["versions"]),2)
            self.assertEqual(saved["errors"],["other · HTTP Error 403: Forbidden"])
            c.save(path,snapshot)
            fetch.side_effect=c.HTTPError(source["url"],403,"Forbidden",None,None)
            with self.assertRaisesRegex(SystemExit, "still unconfirmed"):
                c.collect(retry_crtc=True)
            saved=c.read(path)
            self.assertEqual(saved["documents"]["code"],snapshot["documents"]["code"])
            self.assertEqual(len(saved["errors"]),2)

    def test_eccc_transition_retains_markdown_then_tracks_html_commits(self):
        s = c.sources["licence"]

        def entry(commit, date):
            return dict(sha=commit, commit=dict(committer=dict(date=date)))

        history = [
            entry("next", "2026-12-21T00:00:00Z"),
            entry(c.ECCC_HTML_START, "2026-12-15T18:05:12Z"),
            entry("preview", "2026-11-01T00:00:00Z"),
        ]
        old = dict(
            date="2026-08-25T15:54:58Z", text_sha256="prior", commit="old",
            source=f"https://raw.githubusercontent.com/{c.repo}/old/{s['legacy_path']}",
        )

        def fetch(url):
            if url.startswith("https://api.github.com/"):
                return c.dump(history).encode()
            self.assertTrue(url.endswith("/" + s["path"]))
            text = "Updated" if "/next/" in url else "Initial"
            return (
                f'<link rel="canonical" href="{s["url"]}"><main><p>Outside</p>'
                f'<article class="md-content__inner"><h1>{s["expect"]}'
                f'<a class="headerlink">Heading link</a></h1><p>{text * 40}</p>'
                '</article></main>'
            ).encode()

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            c, "DATA", pathlib.Path(tmp)
        ), patch.object(c, "get", side_effect=fetch) as download:
            versions = [old.copy()]
            c.history("licence", s, versions, None)
            self.assertEqual(versions[0], old)
            self.assertEqual(
                [v["commit"] for v in versions], ["old", c.ECCC_HTML_START, "next"]
            )
            self.assertEqual(
                c.read(c.DATA / versions[-1]["file"])["text"],
                s["expect"] + "\n" + "Updated" * 40,
            )
            download.reset_mock()
            c.history("licence", s, versions, None)
            self.assertEqual(download.call_count, 1)
            self.assertEqual(len(versions), 3)

            history.pop(0)
            with self.assertRaisesRegex(ValueError, "Previous commit missing"):
                c.history("licence", s, versions, None)
            history.pop(0)
            with self.assertRaisesRegex(ValueError, "Previous commit missing"):
                c.history("licence", s, [old.copy()], None)

    def test_eccc_rejects_wrong_canonical_heading_or_truncated_article(self):
        page = (
            '<link rel="canonical" href="https://example.org/"><main>'
            '<article class="md-content__inner"><h1>Licence</h1>'
            f'<p>{"Body" * 50}</p></article></main>'
        )
        for bad in ("example.org", "Licence", "</article>", "md-content__inner"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                c.extract(
                    page.replace(bad, "wrong").encode(), "HTML", "licence",
                    canonical="https://example.org/",
                )
