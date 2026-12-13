"""docnav: printable pages carry a 'Back to Hisaab' button (hidden when printing); other HTML is untouched."""
from datetime import date

from app import docnav
from tests.test_slip import add, new_worker


def test_inject_adds_one_bar_after_body_in_page_language():
    page = '<html lang="hi"><head></head><body><button onclick="window.print()">Print</button></body></html>'
    out = docnav.inject(page)
    assert out.count(docnav.MARK) == 1 and out.index(docnav.MARK) < out.index("<body>")   # in <head>: body unchanged
    assert "वापस हिसाब पर" in out and "Back to Hisaab" in out and "@media print" in out
    assert docnav.inject(out) == out                       # never twice


def test_inject_leaves_non_printable_html_alone():
    page = "<html><body><p>hello</p></body></html>"
    assert docnav.inject(page) == page


def test_complaint_and_slip_pages_have_the_back_button(client, conn):
    from app import identity as _id
    demo = new_worker(client, conn)
    add(conn, demo, date.today().isoformat(), hours=8, amount_paid=200, amount_pending=500)
    tok = _id.issue_token(conn, demo["id"]) if hasattr(_id, "issue_token") else None
    hdr = {"Authorization": f"Bearer {tok}"} if tok else {}
    url = client.post(f"/api/workers/{demo['id']}/complaint/link?official_language=kn-IN", headers=hdr).json()["url"]
    page = client.get(url)
    assert page.status_code == 200 and docnav.MARK in page.text and "hsBack()" in page.text
    assert int(page.headers["content-length"]) == len(page.content)

    url = client.post(f"/api/workers/{demo['id']}/slip/link", json={"period": "week", "language": "en-IN"}).json()["url"]
    page = client.get(url)
    assert docnav.MARK in page.text and page.headers["cache-control"] == "no-store"
