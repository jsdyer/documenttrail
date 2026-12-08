ready = "#diff article ins"


def check(p, w):
    p.click("#context")
    p.select_option("#doc", "privacy")
    p.wait_for_selector("#diff article")
    assert "privacy" in p.inner_text("#name").lower()
    p.select_option("#doc", "usage")
    p.wait_for_selector("#diff article")
    p.reload()
    p.wait_for_selector("#diff article")
    assert p.input_value("#doc") == "usage"
