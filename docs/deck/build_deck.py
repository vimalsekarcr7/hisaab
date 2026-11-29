"""Build the pitch deck HTML from docs/pitch-deck.md (the single source of the deck text).

    python3 docs/deck/build_deck.py          # writes docs/deck/pitch-deck.html
    # then print it to docs/Hisaab-pitch-deck.pdf with headless Chrome:
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new \
        --no-pdf-header-footer --virtual-time-budget=15000 \
        --print-to-pdf=docs/Hisaab-pitch-deck.pdf docs/deck/pitch-deck.html

Standard library only. Slides are 960x540 (16:9); text that would overflow a
slide is shrunk to fit by a small script in the page.
"""
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs" / "pitch-deck.md"
OUT = Path(__file__).with_name("pitch-deck.html")

SOURCES = ("India Labourline (Kochi centre reports), e-Shram portal, Census of India 2011 migration "
           "tables, Economic Survey 2016-17, Sarvam AI pricing and model docs, Voice of India 2026 "
           "telephone-speech ASR benchmark.")


def inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"`(.+?)`", r"<code>\1</code>", out)
    return out


def table(rows: list) -> str:
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    head, body = cells[0], [r for r in cells[1:] if not all(re.fullmatch(r":?-{3,}:?", c) for c in r)]
    th = "".join(f"<th>{inline(c)}</th>" for c in head)
    trs = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>"


def blocks(lines: list) -> str:
    """Markdown subset used by the deck: bullets, numbered steps, tables, bold headings, paragraphs."""
    out, i = [], 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i]); i += 1
            out.append(table(rows))
        elif line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{inline(lines[i][2:])}</li>"); i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
        elif re.match(r"\d+\. ", line):
            items = []
            while i < len(lines) and re.match(r"\d+\. ", lines[i]):
                text = re.sub(r"^\d+\. ", "", lines[i])
                items.append(f"<li>{inline(text)}</li>"); i += 1
            out.append(f"<ol class='steps'>{''.join(items)}</ol>")
        elif re.fullmatch(r"\*\*[^*]+\*\*", line.strip()):
            out.append(f"<h3>{inline(line.strip()[2:-2])}</h3>"); i += 1
        else:
            cls = "callout" if re.match(r"(\*\*)?[A-Z][\w' ]+[:]", line) else "note"
            out.append(f"<p class='{cls}'>{inline(line)}</p>"); i += 1
    return "\n".join(out)


def slide(num: str, title: str, body: str, extra_cls: str = "") -> str:
    foot = (f"<footer><span><b>₹</b> Hisaab · Your Work, Your Record</span>"
            f"<span class='num'>{num}</span></footer>")
    return (f"<section class='slide {extra_cls}'><div class='bar'></div><h2>{inline(title)}</h2>"
            f"<div class='body'>{body}</div>{foot}</section>")


def build() -> str:
    md = SRC.read_text(encoding="utf-8")
    note = re.search(r"^Figures marked \(est\.\).*$", md, re.M).group(0)
    parts = re.split(r"^## Slide (\d+): (.+)$", md, flags=re.M)
    slides = []
    for k in range(1, len(parts), 3):
        n, title, body = parts[k], parts[k + 1].strip(), parts[k + 2]
        body = body.replace("\n---", "").strip("\n")
        slides.append(slide(f"{int(n):02d}", title, blocks(body.split("\n")),
                            "dense" if body.count("|") > 40 else ""))
    cover = """<section class='slide cover'>
  <div class='logo'><span>₹</span> Hisaab</div>
  <h1>Your Work, Your Record</h1>
  <p class='sub'>A voice-first wage diary for India's migrant workers</p>
  <div class='langs' lang='mul'>हिन्दी · বাংলা · ଓଡ଼ିଆ · தமிழ் · తెలుగు · ಕನ್ನಡ · മലയാളം · English</div>
  <p class='meta'>Scaler × Wispr Flow · India Runs on Voice · Round 2<br>
     Theme: Livelihoods and small business · Builder: Vimal Sekar</p>
  <p class='link'>github.com/vimalsekarcr7/hisaab</p>
</section>"""
    notes = slide("", "Notes on figures",
                  f"<p class='note'>{inline(note)}</p><p class='note'><strong>Sources referenced:</strong> "
                  f"{html.escape(SOURCES)}</p>")
    css = (Path(__file__).with_name("deck.css")).read_text(encoding="utf-8")
    fonts = ("https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;600;800"
             "&family=Noto+Sans+Devanagari:wght@400;700&family=Noto+Sans+Bengali:wght@400;700"
             "&family=Noto+Sans+Oriya:wght@400;700&family=Noto+Sans+Tamil:wght@400;700"
             "&family=Noto+Sans+Telugu:wght@400;700&family=Noto+Sans+Kannada:wght@400;700"
             "&family=Noto+Sans+Malayalam:wght@400;700&display=block")
    fit = """<script>
// shrink any slide body whose text would overflow, then flag what still does
document.fonts.ready.then(() => {
  document.querySelectorAll('.slide .body').forEach((b) => {
    let size = parseFloat(getComputedStyle(b).fontSize);
    while (b.scrollHeight > b.clientHeight + 1 && size > 10.5) { size -= 0.5; b.style.fontSize = size + 'px'; }
    if (b.scrollHeight > b.clientHeight + 1) b.dataset.overflow = 'yes';
    b.dataset.size = size;
  });
  document.body.dataset.fitted = 'yes';
});
</script>"""
    return f"""<!doctype html>
<html lang="en" translate="no"><head><meta charset="utf-8">
<title>Hisaab — pitch deck</title>
<link rel="stylesheet" href="{fonts}">
<style>{css}</style></head>
<body>
{cover}
{chr(10).join(slides)}
{notes}
{fit}
</body></html>"""


if __name__ == "__main__":
    OUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
