# Hisaab visual identity: Tarpaulin & Marigold

Visual layer only. No behaviour, API or string changes. Tokens live in one file, `frontend/css/tokens.css`, shared by the app, caseworker dashboard, witness, set-PIN and eval pages.

## Why these colours
They come from an Indian building site: the blue tarpaulin on every camp and scaffold, the marigold hard hat, concrete grey, safety red. The old cream and terracotta read as dated and as a generic template.

| Token | Value | Use |
|---|---|---|
| `--tarp` | `#1F3A93` | brand: header, home hero, nav active, selected tiles |
| `--tarp-deep` | `#152A6E` | pressed/darker surfaces, stat board, voice sheet header |
| `--tarp-tint` | `#E3E8F7` | tags, pressed keys |
| `--marigold` | `#FFB000` | money owed, mic and voice orb, primary actions (text on it is `--ink`) |
| `--marigold-tint` | `#FFF3D1` | demo/offline banners, hold rows |
| `--amber-ink` | `#7A4B00` | "pending" money as text on light surfaces |
| `--concrete` | `#EEF0F2` | app background (cool, not cream) |
| `--surface` | `#FFFFFF` | sheets, lists, tiles |
| `--signal` | `#D62F32` (was #E5383B) | underpaid, overdue, danger. White text on it passes AA |
| `--signal-ink` / `--signal-tint` | `#A61B1E` / `#FEF4F4` | red text on tints / alert backgrounds |
| `--paid` | `#137A38` (was #16A34A) | money received, save button |
| `--paid-tint` | `#E6F4EA` | success backgrounds |
| `--ink` / `--ink-2` | `#14213D` / `#4A5672` | text (deep navy, not black) / secondary text |
| `--line` / `--line-strong` | `#D5DAE1` / `#8793A8` | 2px hairlines / input borders |

### Contrast (WCAG 2.x, computed)
ink on concrete 13.98, ink on white 15.97, ink-2 on concrete 6.42, ink-2 on white 7.33, white on tarp 10.07, white on tarp-deep 13.22, marigold on tarp 5.50 (hero numerals), marigold on tarp-deep 7.22, ink on marigold 8.72, white on signal 4.87, signal on white 4.87, signal-ink on signal-tint 6.96, white on paid 5.43, paid on paid-tint 4.78, amber-ink on white 7.41, amber-ink on marigold-tint 6.70, tarp on white 10.07, tarp on tarp-tint 8.23. All text pairs are at least 4.5. Two shades were darkened from the brief to get there: signal (E5383B gave 4.23 with white text) and paid (16A34A gave 3.30).

## Type
One family, Anek, for every script: Anek Latin plus Anek Devanagari, Bangla, Odia, Tamil, Telugu, Kannada, Malayalam. Loaded from one Google Fonts request (`index.html`), non-blocking (`media=print` swap, `<noscript>` fallback), `font-display: swap`. Only the range `wght 400..800` is requested for each script, plus the `wdth 75..100` axis for Anek Latin only. Google serves per-script unicode-range files, so a Hindi user downloads Devanagari and Latin only. Fallback stack: Noto Sans per script, then system-ui. The service worker caches fonts cache-first. Body weight is 500 (Anek 400 is thin in sunlight).

Scale: 14 / 17 / 20 / 26 / 34 / 56 px (`--t-s --t-b --t-m --t-l --t-xl --t-num`). Body 17px, line-height 1.42 for Indic matras. Sentence case everywhere. Money is Anek Latin at `font-stretch: 75%`, weight 800, tabular lining numerals: hero 60/50/42px by length, stats 24px, ledger 26-44px.

## Principles
1. One bold element: the Home hero. A full-bleed tarpaulin band (hem stitching, no card) with the worker, the amount owed in marigold, the speaker button, and a stat "site board" strip (paid / pending / days) in deep blue. Everything else is concrete, white, flat fills and 2px hairlines.
2. Purposeful radii: pills for chips/status, 14-20px for containers, a full circle only for the mic and voice orb.
3. Colour carries meaning: marigold = money and voice, green = received, red = short/overdue, blue = structure. Ledger cards carry a left bar by state (blue active, red overdue, grey closed; green/marigold/red on entries).
4. No decoration for its own sake: no gradients, no shadows on cards, no all-caps labels, no arrows on buttons, no monospace labels.
5. Motion: one orchestrated moment, the hero amount counts up once per page load (skipped under `prefers-reduced-motion`). Otherwise only feedback: mic/tile press, orb listening pulse (restyled), toasts. Reduced motion disables all animation.
6. Touch and sun: controls at least 48px, visible 3px focus ring (white on blue surfaces), 2px borders, input borders `--line-strong`.

## Illustrations (`frontend/img/`, flat SVG, all under 8 KB)
- `hero-worker.svg` (3 KB): worker with marigold hard hat, red checked gamchha, phone at his ear, scaffold behind. Home hero.
- `setup-pair.svg` (8 KB): woman with a tasla of bricks and a man on the phone. Welcome/language/who screens.
- `empty-ledger.svg` (4 KB): open ledger with a rupee coin. Shown by CSS for every `.empty` state that has an icon (ledger, evidence, injury, team).
All are decorative (`alt=""`); discreet mode hides the hero art.

## Before / after
Before: cream #FEF3C7, terracotta #C2410C, Noto Sans, pink alert card, gradient balance card with three tiles, same rounded card + shadow everywhere. After: concrete and tarp blue, marigold for money, one type family in all 8 scripts, an alert strip, a site-board hero, a grouped More list, language tiles, flat bordered cards with state bars.

## Screenshots
390x844 at 2x, demo worker Ramesh (HS-1001), `docs/design/`: `setup-hi`, `home-hi`, `home-en`, `home-ta`, `home-ml`, `ledger-hi`, `ledger-full-hi`, `confirm-hi`, `confirm-full-hi`, `confirm-ml`, `voice-hi`, `more-hi`, `more-ta`, `complaint-hi`; caseworker at 1280x800: `casework`, `casework-cases`, `casework-login`; illustration sheets `illustration-*`.
