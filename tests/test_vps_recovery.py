import base64
import gzip
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import IncompleteRead
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import archive
import collect
import vps_receipt
import vps_recovery as vps


def stamp(at):
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


class AdapterTests(unittest.TestCase):
    def response(self, req, timeout):
        url = req.full_url
        body = b"%PDF-1.7 " + b"x" * 200 + b"%%EOF" if url.endswith(".pdf") else (
            b"<main>" + b"x" * 200 + b"</main>"
        )
        result = BytesIO(body)
        result.status = 200
        result.geturl = lambda: url
        result.headers = {"Content-Length":str(len(body))}
        self.assertEqual(req.get_method(), "GET")
        self.assertFalse(req.has_header("Authorization"))
        self.assertLessEqual(timeout, 30)
        return result

    @patch("vps_recovery.time.sleep")
    def test_digest_only_and_fixed_addresses(self, sleep):
        with patch("vps_recovery.build_opener") as opener:
            opener.return_value.open.side_effect = self.response
            evidence = vps.collect()
        self.assertEqual(set(evidence), {"documents"})
        self.assertEqual(set(evidence["documents"]), set(vps.DOCUMENTS))
        self.assertEqual(sleep.call_count, 3)
        sources = archive.read(ROOT / "sources.json")
        for key, call in zip(vps.DOCUMENTS, opener.return_value.open.call_args_list):
            req = call.args[0]
            self.assertEqual(req.full_url, sources[key]["url"])
            self.assertEqual(evidence["documents"][key],
                             sha256(self.response(req, 30).read()).hexdigest())

    def test_blocked_or_incomplete_source_cannot_generate_a_receipt(self):
        with patch("vps_recovery.build_opener") as opener:
            op = opener.return_value
            op.open.side_effect = HTTPError("https://example.org", 403, "Forbidden", {}, None)
            with self.assertRaises(HTTPError):
                vps.collect()
            op.open.assert_called_once()
        for body, size, status in [(b"x"*200, 200, 200), (b"x"*200, 250, 200),
                                    (b"x"*200, 200, 206)]:
            with self.subTest(size=size, status=status):
                result = BytesIO(body)
                result.geturl = lambda:"https://crtc.gc.ca/eng/info_sht/g4.htm"
                result.status = status
                result.headers = {"Content-Length":str(size)}
                op = Mock()
                op.open.return_value = result
                with self.assertRaises((ValueError, IncompleteRead)):
                    vps.fingerprint(op, "/eng/info_sht/g4.htm", "HTML")


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        root = patch.object(vps, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)
        self.at = datetime.now(timezone.utc).replace(microsecond=0)-timedelta(minutes=3)
        self.checked = stamp(self.at)
        self.prior = stamp(self.at-timedelta(days=1))
        all_sources = archive.read(ROOT / "sources.json")
        self.sources = {key:all_sources[key] for key in vps.DOCUMENTS}
        archive.save(self.root / "sources.json", self.sources)
        self.path = self.root / "web/data/status.json"
        self.digests = {key:sha256(key.encode()).hexdigest() for key in vps.DOCUMENTS}
        self.proof = {"documents":self.digests}
        docs = {}
        errors = []
        for key, source in self.sources.items():
            error = "HTTP Error 403: Forbidden"
            version = dict(raw_sha256="a"*64, last_raw_sha256=self.digests[key],
                           last_seen=self.prior, source=source["url"], date=self.prior)
            docs[key] = dict(source, checked=self.prior, versions=[version], error=error)
            errors.append(key + " · " + error)
        archive.save(self.path,dict(attempted=self.prior, checked_at=self.prior,
                                    documents=docs, errors=errors))

    def test_confirmed_files_only_update_real_readings_and_identical_bytes(self):
        status = archive.read(self.path)
        status["documents"]["crtc-unlocking"]["error"] = "parse failure"
        status["errors"][1] = "crtc-unlocking · parse failure"
        archive.save(self.path, status)
        self.digests["wireless-code"] = "a"*64  # previous bytes, no longer current
        with patch("builtins.print") as log:
            vps.apply(self.proof, self.checked)
        self.assertIn("::warning::", log.call_args.args[0])
        updated = archive.read(self.path)
        self.assertEqual(updated["attempted"], self.prior)
        self.assertEqual(updated["checked_at"], self.prior)
        self.assertEqual(updated["crtc_recheck"]["changed"], ["wireless-code"])
        self.assertEqual(updated["errors"], status["errors"][1:3])
        for key, doc in updated["documents"].items():
            if key in ("wireless-code","crtc-unlocking"):
                self.assertEqual(doc, status["documents"][key])
                continue
            self.assertEqual(doc["verification"], "vps_digest")
            self.assertNotIn("error", doc)
            self.assertEqual(doc["checked"], self.checked)
            self.assertEqual(doc["versions"][0]["date"], self.prior)
            self.assertEqual(doc["versions"][0]["last_seen"], self.checked)
        with self.assertRaises(ValueError):
            vps.apply(self.proof, self.checked)

    def test_missing_unrelated_malformed_and_changed_evidence_is_rejected(self):
        original = self.path.read_bytes()
        for proof in [{}, {"documents":{}}, {**self.proof,"extra":1},
                      {"documents":{**self.digests,"other":"b"*64}},
                      {"documents":{**self.digests,"internet-code":"X"}},
                      {"documents":dict.fromkeys(self.digests,"a"*64)}]:
            with self.subTest(proof=proof), self.assertRaises(ValueError):
                vps.apply(proof,self.checked)
        for at in (self.at+timedelta(hours=1), self.at-timedelta(hours=2)):
            with self.assertRaises(ValueError):
                vps.apply(self.proof,stamp(at))
        self.sources["internet-code"]["url"] += "?new"
        archive.save(self.root / "sources.json",self.sources)
        with self.assertRaises(ValueError):
            vps.apply(self.proof,self.checked)
        self.assertEqual(self.path.read_bytes(),original)

    def test_late_receipt_cannot_overwrite_a_new_attempt(self):
        status = archive.read(self.path)
        status["attempted"] = stamp(self.at+timedelta(minutes=1))
        archive.save(self.path, status)
        with self.assertRaises(ValueError):
            vps.apply(self.proof, self.checked)
        self.assertEqual(archive.read(self.path),status)

    def test_next_same_cycle_denial_keeps_receipt_and_new_cycle_reports_again(self):
        vps.apply(self.proof,self.checked)
        denied = HTTPError(self.sources["internet-code"]["url"],403,"Forbidden",{},None)
        with patch.object(collect,"DATA",self.path.parent), patch.object(archive,"DATA",self.path.parent), \
                patch.object(collect,"sources",self.sources), patch("urllib.request.urlopen",side_effect=denied), \
                patch.object(collect,"datetime") as clock, patch.dict(archive.os.environ,{"GITHUB_OUTPUT":""}):
            clock.now.return_value = self.at
            clock.fromisoformat.side_effect = datetime.fromisoformat
            collect.collect()
            current = archive.read(self.path)
            self.assertFalse(current["errors"])
            self.assertEqual(current["checked_at"],self.prior)
            for doc in current["documents"].values():
                self.assertEqual(doc["checked"],self.checked)
                self.assertEqual(doc["verification"],"vps_digest")
                self.assertIn("403", doc["retry_note"])
            clock.now.return_value = self.at + timedelta(days=1)
            with patch("builtins.print") as log:
                collect.collect()
            self.assertIn("::warning::", log.call_args.args[0])
            self.assertEqual(len(archive.read(self.path)["errors"]),4)

    def test_direct_success_supersedes_digest(self):
        vps.apply(self.proof,self.checked)
        with patch.object(collect,"DATA",self.path.parent), patch.object(archive,"DATA",self.path.parent), \
                patch.object(collect,"sources",self.sources), patch("urllib.request.urlopen"), \
                patch.object(collect,"record"):
            collect.collect()
        current = archive.read(self.path)
        self.assertNotIn("crtc_recheck",current)
        self.assertTrue(all("verification" not in d for d in current["documents"].values()))

    def test_receiver_requires_first_attempt_bot_dispatch_from_this_repo_on_main(self):
        env = dict(GITHUB_REPOSITORY="jsdyer/documenttrail", GITHUB_EVENT_NAME="workflow_dispatch",
                   GITHUB_REF="refs/heads/main", GITHUB_RUN_ATTEMPT="1",
                   GITHUB_ACTOR=vps_receipt.ACTOR, GITHUB_TRIGGERING_ACTOR=vps_receipt.ACTOR,
                   GITHUB_EVENT_PATH=str(self.root / "event.json"))
        record = dict(v=1, repo=env["GITHUB_REPOSITORY"], checked_at=self.checked, evidence=self.proof)
        encoded = base64.b64encode(gzip.compress(json.dumps(record).encode())).decode()
        archive.save(self.root / "event.json",{"inputs":{"receipt":encoded}})
        self.assertEqual(vps_receipt.receive(env,self.at),(self.proof,self.checked))
        for key,val in dict(GITHUB_REPOSITORY="jsdyer/other", GITHUB_REF="refs/heads/dev",
                            GITHUB_RUN_ATTEMPT="2", GITHUB_TRIGGERING_ACTOR="unknown",
                            GITHUB_ACTOR="unknown", GITHUB_EVENT_NAME="push").items():
            with self.assertRaises(ValueError):
                vps_receipt.receive({**env,key:val},self.at)
