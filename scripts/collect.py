"""Retain distinct text editions, including reversions. Never date a web edit by its crawl."""

from archive import *
from bs4 import BeautifulSoup
from pypdf import PdfReader
from urllib.parse import urlencode
import io, re, sys, unicodedata

sources = read(ROOT / "sources.json")
repo = "ECCC-MSC/open-data"


def normalize(s):
    return "\n".join(
        " ".join(x.split())
        for x in unicodedata.normalize("NFC", s).splitlines()
        if x.strip()
    )


def extract(b, kind, expect=""):
    date = ""
    if kind == "HTML":
        soup = BeautifulSoup(b, "html.parser")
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
        body = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(b)).pages)
        if expect not in body[:1500].lower():
            raise ValueError("Unexpected PDF heading")
    else:
        body = b.decode("utf-8-sig")
    body = normalize(body)
    if len(body) < 150 or "\ufffd" in body:
        raise ValueError("Incomplete text")
    return body, date


def record(k, s, versions, b, url, observed, date="", commit=""):
    body, modified = extract(b, s["kind"], s.get("expect", ""))
    h = sha(body)
    raw = sha(b)
    if versions and versions[-1]["text_sha256"] == h:
        versions[-1]["last_seen"] = observed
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


def collect(seed=None):
    result = read(DATA / "status.json", dict(documents={}))
    errors = []
    for k, s in sources.items():
        old = result["documents"].get(k, dict(versions=[]))
        v = json.loads(dump(old["versions"]))
        try:
            if "path" in s:
                history(k, s, v, seed)
            else:
                f = seed / ("doc-" + k) if seed else None
                b = f.read_bytes() if f else get(s["url"])
                record(
                    k,
                    s,
                    v,
                    b,
                    s["url"],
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
            old["error"] = str(e)[:150]
            errors.append(k + " · " + old["error"])
        result["documents"][k] = {**s, **old}
    if not any(x["versions"] for x in result["documents"].values()):
        raise ValueError("No usable documents")
    finish(result, errors)


if __name__ == "__main__":
    collect(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
