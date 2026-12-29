"""Verify unchanged CRTC files without sending document contents to Actions."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from http.client import IncompleteRead
from pathlib import Path
import re
import time
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://crtc.gc.ca"
DOCUMENTS = {
    "crtc-intervene": ("/eng/info_sht/g4.htm", "HTML", "crtc public proceedings"),
    "crtc-unlocking": ("/eng/archive/2026/2026-306.pdf", "PDF", "2026-306"),
    "wireless-code": ("/eng/phone/mobile/codesimpl.htm", "HTML", "wireless code"),
    "internet-code": ("/eng/internet/code.htm", "HTML", "internet code"),
}
LIMIT = 12_000_000


class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fingerprint(opener, path, kind):
    req = Request(ORIGIN + path, headers={
        "User-Agent": "CoolCode.ca public archive (+https://coolcode.ca/about/)",
        "Accept-Encoding": "identity",
    })
    with opener.open(req, timeout=30) as response:
        if response.status != 200 or response.geturl() != req.full_url:
            raise ValueError("Expected a complete response at the reviewed address")
        body = response.read(LIMIT + 1)
        length = response.headers.get("Content-Length")
        if length is not None and int(length) != len(body):
            raise IncompleteRead(b"")
        if not 150 <= len(body) <= LIMIT:
            raise ValueError("Unexpected CRTC document size")
        if kind == "PDF":
            if not body.startswith(b"%PDF") or b"%%EOF" not in body[-1024:]:
                raise ValueError("Expected a complete PDF")
        elif b"<main" not in body.lower() or b"</main>" not in body.lower():
            raise ValueError("Expected a complete main element")
    return sha256(body).hexdigest()


def collect():
    opener = build_opener(RejectRedirect())
    documents = {}
    for key, (path, kind, _) in DOCUMENTS.items():
        if documents:
            time.sleep(2)
        documents[key] = fingerprint(opener, path, kind)
    return {"documents": documents}


def instant(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def apply(evidence, checked_at):
    # The VPS uses only the standard library. Read the current archive and
    # source configuration exclusively in the main-branch receiver.
    from archive import read, save

    if (not isinstance(evidence, dict) or set(evidence) != {"documents"}
            or not isinstance(evidence["documents"], dict)
            or set(evidence["documents"]) != set(DOCUMENTS)
            or not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
                       for v in evidence["documents"].values())):
        raise ValueError("Expected one digest for each reviewed CRTC document")
    at = datetime.strptime(checked_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    if at.strftime("%Y-%m-%dT%H:%M:%SZ") != checked_at or not now - timedelta(minutes=90) <= at <= now:
        raise ValueError("Expired or future confirmation")
    path = ROOT / "web/data/status.json"
    status = read(path)
    current = status["documents"]
    sources = read(ROOT / "sources.json")
    prior = status.get("crtc_recheck", {}).get("attempted", status["attempted"])
    if at <= max(instant(status["attempted"]), instant(prior)):
        raise ValueError("A newer collection already exists")
    if set(current) != set(sources):
        raise ValueError("Archive configuration changed")
    matched, changed = [], []
    for key, (url, kind, expect) in DOCUMENTS.items():
        doc = current[key]
        for values in (doc, sources[key]):
            if (values.get("url") != ORIGIN + url or values.get("kind") != kind
                    or values.get("expect") != expect or values.get("path")):
                raise ValueError("CRTC source definition changed")
        error = doc.get("error", "")
        if not error.startswith("HTTP Error 403:"):
            continue
        edition = doc["versions"][-1]
        if edition["source"] != doc["url"] or at <= max(instant(doc["checked"]), instant(edition["last_seen"])):
            raise ValueError("Unmatched or newer CRTC edition")
        if evidence["documents"][key] != edition.get("last_raw_sha256", edition["raw_sha256"]):
            changed.append(key)
            continue
        # A digest can confirm the current bytes only. Neither changed text
        # nor changed markup can be imported by this path.
        status["errors"].remove(key + " · " + error)
        doc.pop("error")
        doc.pop("retry_note", None)
        doc.update(checked=checked_at, verification="vps_digest")
        edition["last_seen"] = checked_at
        matched.append(key)
    if not matched:
        raise ValueError("No unresolved CRTC 403 matched the latest saved bytes")
    if sorted(status["errors"]) != sorted(
        k + " · " + doc["error"] for k, doc in current.items() if doc.get("error")
    ):
        raise ValueError("Source error list and documents disagree")
    status["crtc_recheck"] = dict(attempted=checked_at, documents=matched,
                                  changed=changed, method="vps_digest")
    save(path, status)
    print("Confirmed unchanged CRTC documents", ", ".join(matched))
    if changed:
        print("::warning::CRTC files require direct review", ", ".join(changed))
