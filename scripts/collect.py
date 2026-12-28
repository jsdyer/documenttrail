"""Retain distinct text editions, including reversions. Never date a web edit by its crawl."""

from archive import *
from bs4 import BeautifulSoup
from pypdf import PdfReader
from urllib.parse import urlencode
import argparse, io, re, unicodedata
from datetime import timedelta
from urllib.error import HTTPError
from urllib.parse import urlsplit

sources = read(ROOT / "sources.json")
repo = "ECCC-MSC/open-data"
# Last English build shipped with MSC Open Data 3.0.0. The old Markdown
# history and the new HTML history have different paths and commit IDs.
ECCC_HTML_START = "b8d99f7d122fdf3f128f013b1ae91d4d2abb355e"


def normalize(s):
    return "\n".join(
        " ".join(x.split())
        for x in unicodedata.normalize("NFC", s).splitlines()
        if x.strip()
    )


def pages(b):
    return [normalize(p.extract_text() or "") for p in PdfReader(io.BytesIO(b)).pages]


def extract(b, kind, expect="", pdf=None, *, canonical=None):
    date = ""
    if kind == "HTML":
        soup = BeautifulSoup(b, "html.parser")
        if canonical:
            link = soup.select_one('link[rel="canonical"]')
            if not link or link.get("href") != canonical or b"</article>" not in b:
                raise ValueError("Wrong or incomplete ECCC page")
            node = soup.select_one("main article.md-content__inner")
            if node:
                for anchor in node.select("a.headerlink"):
                    anchor.decompose()
        else:
            node = soup.select_one("main")
        if not node or not node.h1 or expect not in normalize(node.h1.text).lower():
            raise ValueError("Unexpected document heading")
        t = soup.select_one('#wb-dtmd time, [property="dateModified"]')
        if t:
            date = t.get("datetime") or t.get("content") or t.text.strip()
        for n in node.select(
            "nav,script,style,form,aside,footer,button,#wb-dtmd,.pagedetails,.wb-inv,.gc-prtts,.gc-srvinfo"
        ):
            n.decompose()
        for n in node.select("p,h1,h2,h3,h4,h5,h6,li,tr,br,dt,dd,div,section"):
            n.insert_before("\n")
            n.insert_after("\n")
        for n in node.select("td,th"):
            n.insert_after(" | ")
        body = node.get_text()
    elif kind == "PDF":
        if not b.startswith(b"%PDF"):
            raise ValueError("Expected PDF")
        body = "\n".join(pdf if pdf is not None else pages(b))
        if expect not in body[:1500].lower():
            raise ValueError("Unexpected PDF heading")
    else:
        body = b.decode("utf-8-sig")
    body = normalize(body)
    if len(body) < 150 or "\ufffd" in body:
        raise ValueError("Incomplete text")
    return body, date


def record(k, s, versions, b, url, observed, date="", commit=""):
    pdf = pages(b) if s["kind"] == "PDF" and b.startswith(b"%PDF") else None
    body, modified = extract(
        b, s["kind"], s.get("expect", ""), pdf,
        canonical=s.get("url") if s.get("path") else None,
    )
    extra = {}
    if pdf is not None:
        page_file = f"pages/{k}/{sha(b)[:22]}.json"
        save(DATA / page_file, dict(pages=pdf))
        extra = dict(
            page_file=page_file, empty_pages=[i + 1 for i, t in enumerate(pdf) if not t]
        )
    h = sha(body)
    raw = sha(b)
    if versions and versions[-1]["text_sha256"] == h:
        previous = versions[-1]
        if raw != previous.get("last_raw_sha256", previous["raw_sha256"]):
            previous.setdefault("byte_changes", []).append(
                dict(observed=observed, sha256=raw, source=url, **extra)
            )
        previous.update(extra)
        previous["last_seen"] = observed
        versions[-1]["last_raw_sha256"] = raw
        if commit:
            versions[-1]["last_commit"] = commit
        return
    path = f"text/{k}/{h[:22]}.json"
    save(DATA / path, dict(text=body))
    versions.append(
        dict(
            file=path,
            text_sha256=h,
            raw_sha256=raw,
            source=url,
            observed=observed,
            last_seen=observed,
            date=date or observed,
            modified=modified,
            commit=commit,
            **extra,
        )
    )


def history(k, s, versions, seed):
    path = s["path"]
    if seed:
        entries = (
            read(f)
            for f in (seed / "docversions" / path.replace("/", "_")).glob("*.json")
        )
        for x in sorted(entries, key=lambda row: row["date"]):
            record(
                k,
                s,
                versions,
                x["body"].encode(),
                x["url"],
                x["checked"],
                x["date"],
                x["sha"],
            )
        if not versions:
            raise ValueError("No saved editions")
        return
    last = versions[-1].get("last_commit", versions[-1]["commit"]) if versions else None
    # Cross the reviewed change of format only once. Never treat an arbitrary
    # missing commit as a reset, or import pre-release builds as public edits.
    migration = bool(s.get("legacy_path")) and (
        not versions or versions[-1]["source"] ==
        f"https://raw.githubusercontent.com/{repo}/{last}/{s['legacy_path']}"
    )
    if migration:
        last = ECCC_HTML_START
    changes = []
    for page in range(1, 11):
        url = (
            "https://api.github.com/repos/"
            + repo
            + "/commits?"
            + urlencode(dict(path=path, per_page=30, page=page))
        )
        entries = json.loads(get(url))
        if not entries and page == 1:
            raise ValueError("Document history missing")
        for row in entries:
            if row["sha"] == last:
                if migration:
                    changes.append(row)
                break
            changes.append(row)
        else:
            if not last:
                break
            if len(entries) < 30:
                raise ValueError("Previous commit missing, review file history")
            continue
        break
    else:
        raise ValueError("History exceeded paging limit")
    for row in reversed(changes):
        url = f"https://raw.githubusercontent.com/{repo}/" + row["sha"] + "/" + path
        record(
            k,
            s,
            versions,
            get(url),
            url,
            now(),
            row["commit"]["committer"]["date"],
            row["sha"],
        )


def current_crtc_check(source, saved, error, at):
    """A failed retry can use an actual reading from this same daily cycle."""
    if not isinstance(error, HTTPError) or error.code != 403:
        return False
    if urlsplit(source.get("url", "")).hostname != "crtc.gc.ca":
        return False
    if not saved.get("versions") or not saved.get("checked") or saved.get("error"):
        return False
    if any(saved.get(key) != source.get(key) for key in ("url", "kind", "expect")):
        return False
    due = at.replace(hour=9, minute=41, second=0, microsecond=0)
    if at < due:
        due -= timedelta(days=1)
    return due <= datetime.fromisoformat(saved["checked"]) <= at


def collect(seed=None, *, retry_crtc=False):
    result = read(DATA / "status.json", dict(documents={}))
    prior_complete = result.get("checked_at")
    errors = []
    retried = []
    if retry_crtc:
        if seed or set(result["documents"]) != set(sources):
            raise ValueError("Targeted checks require a direct connection and matching document list")
        for k, s in sources.items():
            saved = result["documents"][k]
            if any(saved.get(field) != s.get(field) for field in ("url", "kind", "expect", "path")):
                raise ValueError(f"Source changed for {k}. Run a full collection first.")
    else:
        result.pop("crtc_recheck", None)
    for k, s in sources.items():
        old = result["documents"].get(k, dict(versions=[]))
        if retry_crtc:
            if not old.get("error") or urlsplit(s.get("url", "")).hostname != "crtc.gc.ca":
                if old.get("error"):
                    errors.append(k + " · " + old["error"])
                continue
            retried.append(k)
        v = json.loads(dump(old["versions"]))
        try:
            if "path" in s:
                history(k, s, v, seed)
            else:
                f = seed / ("doc-" + k) if seed else None
                final = s["url"]
                if f:
                    b = f.read_bytes()
                else:
                    import urllib.request

                    req = urllib.request.Request(
                        final,
                        headers={
                            "User-Agent": "CoolCode.ca public archive (+https://coolcode.ca/about/)"
                        },
                    )
                    with urllib.request.urlopen(req, timeout=45) as response:
                        final = response.geturl()
                        if not final.startswith("https://"):
                            raise ValueError("Unexpected redirect")
                        b = response.read(55000001)
                        if not b or len(b) > 55000000:
                            raise ValueError("Unexpected document size")
                record(
                    k,
                    s,
                    v,
                    b,
                    final,
                    (
                        datetime.fromtimestamp(
                            f.stat().st_mtime, timezone.utc
                        ).isoformat()
                        if f
                        else now()
                    ),
                )
            old = dict(versions=v, checked=now())
        except Exception as e:
            if current_crtc_check(s, old, e, datetime.now(timezone.utc)):
                old["retry_note"] = (
                    "The retry returned HTTP 403. The successful check above covers this daily collection."
                )
                print(k, old["retry_note"], old["checked"])
            else:
                old.pop("retry_note", None)
                old["error"] = str(e)[:150]
                errors.append(k + " · " + old["error"])
        result["documents"][k] = {**s, **old}
    if not any(x["versions"] for x in result["documents"].values()):
        raise ValueError("No usable documents")
    if retry_crtc:
        # A targeted retry is never a full check. Keep the previous all-source
        # timestamps and any outstanding failures from other publishers.
        if not retried:
            print("No incomplete CRTC documents to retry.")
            return
        result["crtc_recheck"] = dict(attempted=now(), documents=retried)
        result["errors"] = errors
        save(DATA / "status.json", result)
        unresolved = [key for key in retried if result["documents"][key].get("error")]
        if unresolved:
            raise SystemExit("CRTC documents still unconfirmed · " + ", ".join(unresolved))
        return
    confirmed = None
    if not errors and any(d.get("retry_note") for d in result["documents"].values()):
        # Never let a blocked retry advance the time of the last complete direct pass.
        confirmed = prior_complete or min(
            d["checked"] for d in result["documents"].values()
        )
    finish(result, errors, confirmed=confirmed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("seed", type=Path, nargs="?")
    parser.add_argument("--retry-crtc", action="store_true",
                        help="Only retry unresolved CRTC documents against their original URLs")
    collect(**vars(parser.parse_args()))
