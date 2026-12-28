# A revision can contain only deletions, including removed Markdown syntax.
ready = "#diff article :is(ins, del)"


def check(p, w):
    if p.locator("#notice details").count():
        p.click("#notice summary")
        assert p.locator("#notice li a").count() > 0
        assert "Last verified" in p.inner_text("#notice") or "No successful check" in p.inner_text("#notice")
        p.click("#notice summary")
    p.click("#context")
    p.select_option("#doc", "privacy")
    p.wait_for_selector("#diff article")
    assert "privacy" in p.inner_text("#name").lower()
    p.select_option("#doc", "usage")
    p.wait_for_selector("#diff article")
    p.click("#span")
    p.wait_for_selector("#changes")
    assert p.eval_on_selector("#a", "s=>s.selectedIndex===0")
    p.click("#next")
    assert p.input_value("#jump") == "1"
    p.click("#previous")
    assert int(p.input_value("#jump")) == p.locator("#diff article").count()
    p.reload()
    p.wait_for_selector("#diff article")
    assert p.input_value("#doc") == "usage"

    p.select_option("#doc", "crtc-unlocking")
    p.wait_for_selector("#pages select")
    assert p.locator("#pages option").count() > 0
    p.fill("#q", "complaint with your bank")
    assert p.input_value("#doc") == "bank-complaints"

    root = p.url.split("?")[0]
    p.goto(root + "?doc=missing-document")
    p.wait_for_selector("#link-warning")
    assert p.input_value("#doc") == ""
    assert not p.locator("#diff article").count()
    p.select_option("#doc", "licence")
    p.wait_for_selector("#diff article")
    assert not p.is_visible("#link-warning")
    p.goto(root + "?doc=licence&from=obsolete")
    p.wait_for_selector("#link-warning")
    assert "edition is unavailable" in p.inner_text("#link-warning")
    assert p.input_value("#doc") == "licence"
