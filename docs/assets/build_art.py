"""Build the README art (docs/assets/*.svg) in the style of "KAI - The Genjutsu Breaker.pptx".

Stdlib only. Fetches subsetted fonts (Oswald, JetBrains Mono, Inter, Noto Serif JP; all SIL OFL)
from the Google Fonts API, limited to the characters each SVG uses, and embeds them as data URIs
so the SVGs render identically when GitHub serves them as images.

    python docs/assets/build_art.py
"""

from __future__ import annotations

import base64
import math
import re
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent

# Palette and type from the deck.
BG, PANEL, FRAME = "#050507", "#09090C", "#0C0C10"
RED_DARK, RED, RED_BRIGHT, RED_SOFT = "#7F1D1D", "#DC2626", "#EF4444", "#F87171"
LINE, ZINC6, ZINC5, ZINC4, ZINC3, ZINC1 = "#27272A", "#52525B", "#71717A", "#A1A1AA", "#D4D4D8", "#F4F4F5"

FONTS = {  # css class -> (Google Fonts family, axis spec)
    "osw7": ("Oswald", "wght@700"),
    "osw5": ("Oswald", "wght@500"),
    "mono7": ("JetBrains Mono", "wght@700"),
    "mono5": ("JetBrains Mono", "wght@500"),
    "inter4": ("Inter", "wght@400"),
    "inter6": ("Inter", "wght@600"),
    "interi": ("Inter", "ital,wght@1,400"),
    "jp": ("Noto Serif JP", "wght@900"),
}
MONO_ADVANCE = 0.6  # JetBrains Mono advance width, in em


class Svg:
    def __init__(self, w: int, h: int, title: str, desc: str):
        self.w, self.h, self.title, self.desc = w, h, title, desc
        self.parts: list[str] = []
        self.css: list[str] = []
        self.defs: list[str] = []
        self.chars: dict[str, set[str]] = {}

    def add(self, s: str) -> None:
        self.parts.append(s)

    def text(self, x, y, s, font, size, fill, *, anchor="start", ls=0, cls="", extra="") -> None:
        self.chars.setdefault(font, set()).update(s)
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        c = f"{font} {cls}".strip()
        self.add(f'<text x="{x}" y="{y}" class="{c}" font-size="{size}" fill="{fill}"{a}{l}{extra}>{escape(s)}</text>')

    def runs(self, x, y, runs, font, size, *, cls="") -> None:
        """One line of differently coloured runs: [(text, fill), ...]."""
        spans = []
        for s, fill in runs:
            self.chars.setdefault(font, set()).update(s)
            spans.append(f'<tspan fill="{fill}">{escape(s)}</tspan>')
        c = f"{font} {cls}".strip()
        self.add(f'<text x="{x}" y="{y}" class="{c}" font-size="{size}" xml:space="preserve">{"".join(spans)}</text>')

    def render(self) -> str:
        faces = []
        for cls, chars in sorted(self.chars.items()):
            family, axes = FONTS[cls]
            data = fetch_font(family, axes, "".join(sorted(chars)))
            faces.append(
                f"@font-face{{font-family:'k-{cls}';src:url(data:font/ttf;base64,{data}) format('truetype');}}"
                f".{cls}{{font-family:'k-{cls}',sans-serif;}}"
            )
        style = "".join(faces) + "".join(self.css)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" role="img" aria-labelledby="title desc">'
            f'<title id="title">{escape(self.title)}</title><desc id="desc">{escape(self.desc)}</desc>'
            f"<defs><style>{style}</style>{''.join(self.defs)}</defs>"
            + "\n".join(self.parts)
            + "</svg>\n"
        )


def fetch_font(family: str, axes: str, chars: str) -> str:
    q = urllib.parse.urlencode({"family": f"{family}:{axes}", "text": chars})
    css = urllib.request.urlopen(f"https://fonts.googleapis.com/css2?{q}", timeout=30).read().decode()
    url = re.search(r"url\((https://[^)]+)\)", css).group(1)
    return base64.b64encode(urllib.request.urlopen(url, timeout=30).read()).decode()


def mono_w(s: str, size: float, ls: float = 0) -> float:
    return len(s) * (size * MONO_ADVANCE + ls)


def polyline_len(pts) -> float:
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def pts_str(pts) -> str:
    return " ".join(f"{x},{y}" for x, y in pts)


def check_path(x: float, y: float) -> str:
    return f"M{x} {y - 5} l5 5 l9 -11"


def reduced_motion(svg: Svg) -> None:
    svg.css.append("@media (prefers-reduced-motion: reduce){.a{animation:none!important}}")


# --------------------------------------------------------------------------------------------- hero
def hero() -> Svg:
    W, H = 1280, 720  # 13.33in x 7.5in slide at 96 px/in
    s = Svg(
        W, H,
        "KAI: The Genjutsu Breaker",
        "AI generates. KAI verifies. A passing test suite is cracked by one counterexample: "
        "VIOLATED, caller A receives a row owned by tenant ''. Break the illusion of correctness.",
    )
    s.defs.append(
        f'<clipPath id="round"><rect width="{W}" height="{H}" rx="18"/></clipPath>'
        f'<radialGradient id="glow"><stop offset="0" stop-color="{RED}" stop-opacity=".28"/>'
        f'<stop offset="1" stop-color="{RED}" stop-opacity="0"/></radialGradient>'
        '<filter id="blur" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="6"/></filter>'
        '<filter id="blur2" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="3"/></filter>'
        f'<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse">'
        f'<circle cx="1" cy="1" r="1" fill="#141418"/></pattern>'
    )
    s.add('<g clip-path="url(#round)">')
    s.add(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
    s.add(f'<rect x="546" width="{W - 546}" height="{H}" fill="{PANEL}"/>')
    s.add(f'<rect x="546" width="{W - 546}" height="{H}" fill="url(#dots)"/>')
    s.add(f'<rect x="544" width="2" height="{H}" fill="{RED_DARK}"/>')

    # ---- left panel: title block
    s.text(60, 66, "// GENJUTSU RELEASE · FORMAL LOGIC", "mono5", 14, RED_BRIGHT, ls=2)
    s.add(f'<circle cx="118" cy="262" r="190" fill="url(#glow)"/>')
    s.text(56, 306, "解", "jp", 112, RED, extra=' filter="url(#blur)" opacity=".55"')
    s.text(56, 306, "解", "jp", 112, RED)
    s.add(f'<rect x="194" y="221" width="2" height="92" fill="{RED_DARK}"/>')
    s.text(216, 282, "KAI", "osw7", 84, ZINC1, ls=6)
    s.text(218, 316, "THE GENJUTSU BREAKER", "osw5", 22, ZINC4, ls=4)
    s.add(f'<rect x="60" y="356" width="64" height="3" fill="{RED}"/>')
    s.add(f'<rect x="124" y="357" width="376" height="1" fill="{LINE}"/>')
    s.text(60, 408, "Every illusion is built from", "inter4", 21, ZINC3)
    s.text(60, 438, "what you already believe.", "inter4", 21, ZINC3)
    s.text(60, 474, "That is why it holds.", "interi", 18, ZINC5)
    s.add(f'<rect x="60" y="585" width="440" height="1" fill="{LINE}"/>')
    s.text(60, 628, "AI GENERATES. KAI VERIFIES.", "mono7", 22, ZINC1, ls=1)
    s.text(60, 664, "Break the illusion of correctness.", "inter4", 18, RED_SOFT)

    # ---- right panel: the illusion (a green-looking test run) and its release
    fx, fy, fw, fh = 590, 44, 638, 492
    s.add(f'<rect x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="8" fill="{FRAME}" stroke="{LINE}"/>')
    s.runs(622, 86, [("$ ", RED_BRIGHT), ("pytest tests/test_tenant_isolation.py", ZINC5)], "mono5", 14)
    s.add(f'<rect x="{fx}" y="106" width="{fw}" height="1" fill="#1C1C21"/>')
    tests = [
        "test_caller_sees_own_rows",
        "test_other_tenant_is_hidden",
        "test_admin_scope_respected",
        "test_pagination_keeps_tenant",
        "test_new_tenant_gets_nothing",
    ]
    s.add('<g class="a rows">')
    strikes = []
    for i, name in enumerate(tests):
        y = 148 + i * 40
        s.add(f'<path d="{check_path(624, y)}" fill="none" stroke="{ZINC4}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
        s.text(652, y, name, "mono5", 16, ZINC3)
        s.text(1196, y, "PASSED", "mono5", 14, ZINC5, anchor="end", ls=1)
        sw = mono_w("PASSED", 14, 1) + 8
        strikes.append(f'<rect class="a strike" x="{1196 - sw + 3:.1f}" y="{y - 6}" width="{sw:.1f}" height="2" '
                       f'fill="{RED_BRIGHT}" style="animation-delay:{i * 0.08:.2f}s"/>')
    s.add("</g>")
    s.parts.extend(strikes)
    s.runs(622, 354, [("5 passed in 0.42s", ZINC4), ("   // the illusion agreeing with itself", ZINC6)], "mono5", 14)

    # the crack, drawn across the passing suite
    crack = [(1228, 118), (1166, 148), (1128, 142), (1084, 194), (1042, 186), (994, 236), (950, 228),
             (902, 280), (852, 268), (804, 318), (762, 308), (714, 352), (662, 342), (590, 384)]
    branches = [
        [(1084, 194), (1102, 224), (1094, 252)],
        [(950, 228), (930, 204), (912, 200)],
        [(902, 280), (918, 304)],
        [(762, 308), (774, 338), (792, 348)],
        [(1166, 148), (1180, 178)],
    ]
    L = math.ceil(polyline_len(crack))
    s.css.append(
        f".crack{{stroke-dasharray:{L};stroke-dashoffset:0;animation:draw 10s ease-in-out infinite both}}"
        f".branch{{stroke-dasharray:80;stroke-dashoffset:0;animation:drawb 10s ease-out infinite both}}"
        f"@keyframes draw{{0%,12%{{stroke-dashoffset:{L};opacity:1}}26%,88%{{stroke-dashoffset:0;opacity:1}}"
        f"96%,100%{{stroke-dashoffset:0;opacity:0}}}}"
        "@keyframes drawb{0%,24%{stroke-dashoffset:80;opacity:1}32%,88%{stroke-dashoffset:0;opacity:1}"
        "96%,100%{stroke-dashoffset:0;opacity:0}}"
        ".rows{animation:jolt 10s linear infinite both}"
        "@keyframes jolt{0%,25%{transform:translate(0,0);opacity:1}26%{transform:translate(-3px,1px)}"
        "27%{transform:translate(4px,-1px)}28%{transform:translate(-2px,0)}30%{transform:translate(0,0);opacity:.5}"
        "88%{opacity:.5}96%,100%{opacity:1}}"
        ".strike{transform-box:fill-box;transform-origin:left center;animation:strike 10s ease-out infinite both}"
        "@keyframes strike{0%,30%{transform:scaleX(0)}36%,88%{transform:scaleX(1);opacity:1}"
        "96%,100%{transform:scaleX(1);opacity:0}}"
        ".verdict{animation:verdict 10s ease-out infinite both}"
        "@keyframes verdict{0%,32%{opacity:0;transform:translateY(10px)}40%,88%{opacity:1;transform:translateY(0)}"
        "96%,100%{opacity:0;transform:translateY(0)}}"
        ".flash{animation:flash 10s linear infinite both}"
        "@keyframes flash{0%,24%{opacity:0}26%{opacity:.55}34%,100%{opacity:0}}"
    )
    reduced_motion(s)
    s.add(f'<rect class="a flash" x="{fx}" y="{fy}" width="{fw}" height="{fh}" rx="8" fill="{RED}" opacity="0"/>')
    s.add(f'<polyline class="a crack" points="{pts_str(crack)}" fill="none" stroke="{RED}" stroke-width="9" '
          f'stroke-linejoin="round" opacity=".45" filter="url(#blur2)"/>')
    s.add(f'<polyline class="a crack" points="{pts_str(crack)}" fill="none" stroke="{RED_BRIGHT}" '
          f'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>')
    for b in branches:
        s.add(f'<polyline class="a branch" points="{pts_str(b)}" fill="none" stroke="{RED_SOFT}" '
              f'stroke-width="1.4" stroke-linecap="round"/>')

    # the release: one validated counterexample
    s.add('<g class="a verdict">')
    s.add(f'<rect x="622" y="392" width="574" height="118" rx="6" fill="#160909" stroke="{RED_DARK}"/>')
    s.add(f'<rect x="642" y="410" width="{mono_w("VIOLATED", 14, 1) + 24:.0f}" height="28" rx="4" fill="{RED}"/>')
    s.text(654, 429, "VIOLATED", "mono7", 14, "#FFFFFF", ls=1)
    s.text(1176, 429, "sql_isolation_v1 · deductive", "mono5", 13, ZINC4, anchor="end")
    s.runs(642, 470, [("witness  ", RED_SOFT), ("caller 'A' receives a row of tenant ''", ZINC1)], "mono5", 15)
    s.runs(642, 496, [("replayed independently · ", ZINC5), ("witness_validated: true", ZINC4)], "mono5", 13)
    s.add("</g>")

    # the seal: 解, stamped once the counterexample is shown
    s.css.append(
        ".seal{transform-box:fill-box;transform-origin:center;transform:rotate(-8deg);animation:seal 10s cubic-bezier(.2,1.6,.4,1) infinite both}"
        "@keyframes seal{0%,40%{opacity:0;transform:rotate(-8deg) scale(1.9)}46%,88%{opacity:1;transform:rotate(-8deg) scale(1)}"
        "96%,100%{opacity:0;transform:rotate(-8deg) scale(1)}}"
    )
    s.add('<g class="a seal">')
    s.add(f'<rect x="1124" y="314" width="64" height="64" rx="6" fill="{RED}" fill-opacity=".14" stroke="{RED}" stroke-width="3"/>')
    s.add(f'<rect x="1129" y="319" width="54" height="54" rx="3" fill="none" stroke="{RED}" stroke-width="1" opacity=".7"/>')
    s.text(1156, 360, "解", "jp", 40, RED_BRIGHT, anchor="middle")
    s.add("</g>")

    # ---- captions under the frame
    s.add(f'<rect x="590" y="585" width="638" height="1" fill="{LINE}"/>')
    s.add(f'<rect x="908" y="608" width="1" height="68" fill="{LINE}"/>')
    s.text(590, 622, "01 // THE ILLUSION", "mono5", 14, RED_BRIGHT, ls=2)
    s.text(590, 652, "Passing tests agreeing", "inter4", 18, ZINC3)
    s.text(590, 676, "with themselves.", "inter4", 18, ZINC3)
    s.text(938, 622, "02 // THE RELEASE", "mono5", 14, ZINC1, ls=2)
    s.text(938, 652, "One counterexample", "inter4", 18, ZINC3)
    s.text(938, 676, "cracks the spell.", "inter4", 18, ZINC3)
    s.add("</g>")
    s.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="none" stroke="{LINE}"/>')
    return s


# ---------------------------------------------------------------------------------- catch a bug
KEYWORDS = {"SELECT", "FROM", "WHERE", "OR", "WITH", "AS"}


def sql_runs(q: str, bad: str | None = None):
    """Colour SQL: keywords dim, params soft, the offending fragment red."""
    runs = []
    pre, frag, post = (q.partition(bad) if bad else (q, "", ""))
    for chunk, colour_bad in ((pre, False), (frag, True), (post, False)):
        for tok in re.split(r"(\s+|[(),])", chunk):
            if not tok:
                continue
            if colour_bad:
                fill = RED_BRIGHT
            elif tok in KEYWORDS:
                fill = ZINC5
            elif tok.startswith(":"):
                fill = RED_SOFT
            else:
                fill = "#E4E4E7"
            runs.append((tok, fill))
    return runs


def catch() -> Svg:
    W, H = 1280, 440
    s = Svg(
        W, H,
        "See it catch a bug",
        "Three versions of a multi-tenant query. "
        "SELECT id FROM orders WHERE tenant_id = :t is PROVEN for every caller and every row. "
        "Adding OR tenant_id = '' is VIOLATED: caller A receives a row owned by tenant ''. "
        "Wrapping it in a CTE is UNSUPPORTED, because CTEs are outside the verified boundary.",
    )
    s.defs.append(f'<clipPath id="round"><rect width="{W}" height="{H}" rx="18"/></clipPath>')
    s.add('<g clip-path="url(#round)">')
    s.add(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
    s.text(48, 58, "// ONE QUESTION · THREE QUERIES", "mono5", 14, RED_BRIGHT, ls=2)
    s.text(48, 96, "Does a caller only ever see its own tenant's rows?", "inter6", 26, ZINC1)
    s.text(W - 48, 96, "verified over every input, not the ones you tried", "inter4", 15, ZINC5, anchor="end")

    q_ok = "SELECT id FROM orders WHERE tenant_id = :t"
    q_bad = "SELECT id FROM orders WHERE tenant_id = :t OR tenant_id = ''"
    bad_frag = "OR tenant_id = ''"
    rows = [
        ([q_ok], None, "PROVEN", "for every caller and every row"),
        ([q_bad], bad_frag, "VIOLATED", "witness: caller 'A' gets a row of tenant ''"),
        (["WITH orders AS (SELECT id, tenant_id FROM other_orders)", q_ok], None, "UNSUPPORTED",
         "CTEs are outside the verified boundary"),
    ]
    top, rh, size = 124, 100, 17
    pill_x = 880
    s.css.append(
        ".pulse{animation:pulse 2.4s ease-in-out infinite}"
        "@keyframes pulse{0%,100%{opacity:.15}50%{opacity:.6}}"
        ".squig{stroke-dasharray:200;animation:squig 6s ease-out infinite both}"
        "@keyframes squig{0%,10%{stroke-dashoffset:200}30%,100%{stroke-dashoffset:0}}"
    )
    reduced_motion(s)
    for i, (lines, bad, verdict, note) in enumerate(rows):
        y0 = top + i * rh
        s.add(f'<rect x="48" y="{y0}" width="{W - 96}" height="1" fill="{LINE}"/>')
        if verdict == "VIOLATED":
            s.add(f'<rect x="32" y="{y0 + 1}" width="{W - 64}" height="{rh - 1}" rx="6" fill="#140707"/>')
        first = y0 + (rh // 2 + 6 if len(lines) == 1 else rh // 2 - 7)
        for j, line in enumerate(lines):
            s.runs(48, first + j * 28, sql_runs(line, bad), "mono5", size)
        if bad:
            cw = size * MONO_ADVANCE
            x0 = 48 + q_bad.index(bad) * cw
            x1 = x0 + len(bad) * cw
            yy = first + 9
            d = f"M{x0:.1f} {yy}" + "".join(
                f" q{3:.0f} {-4 if k % 2 == 0 else 4} 6 0" for k in range(int((x1 - x0) // 6))
            )
            s.add(f'<path class="a squig" d="{d}" fill="none" stroke="{RED_BRIGHT}" stroke-width="1.6"/>')
        # verdict pill
        pw = mono_w(verdict, 14, 1) + 26
        py = y0 + rh // 2 - 24
        if verdict == "VIOLATED":
            s.add(f'<rect class="a pulse" x="{pill_x - 6}" y="{py - 6}" width="{pw + 12}" height="40" rx="8" '
                  f'fill="none" stroke="{RED}" stroke-width="2"/>')
            s.add(f'<rect x="{pill_x}" y="{py}" width="{pw:.0f}" height="28" rx="4" fill="{RED}"/>')
            fill = "#FFFFFF"
        elif verdict == "PROVEN":
            s.add(f'<rect x="{pill_x + .5}" y="{py + .5}" width="{pw:.0f}" height="27" rx="4" fill="none" stroke="{ZINC1}"/>')
            fill = ZINC1
        else:
            s.add(f'<rect x="{pill_x + .5}" y="{py + .5}" width="{pw:.0f}" height="27" rx="4" fill="none" stroke="#3F3F46"/>')
            fill = ZINC4
        s.text(pill_x + 13, py + 19, verdict, "mono7", 14, fill, ls=1)
        s.text(pill_x, py + 54, note, "inter4", 15, RED_SOFT if verdict == "VIOLATED" else ZINC4)
    s.add(f'<rect x="48" y="{top + 3 * rh}" width="{W - 96}" height="1" fill="{LINE}"/>')
    s.add("</g>")
    s.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="none" stroke="{LINE}"/>')
    return s


# ------------------------------------------------------------------------------- divider, footer
def divider() -> Svg:
    W, H = 1280, 56
    s = Svg(W, H, "Reference", "Section divider: the reference manual follows.")
    label = "// THE MANUAL"
    s.text(0, 34, label, "mono5", 15, RED_BRIGHT, ls=3)
    x = mono_w(label, 15, 3) + 24
    s.add(f'<rect x="{x:.0f}" y="28" width="56" height="3" fill="{RED}"/>')
    s.add(f'<rect x="{x + 56:.0f}" y="29" width="{W - x - 56:.0f}" height="1" fill="{ZINC4}" opacity=".45"/>')
    return s


CHAPTERS = [
    ("01", "THE ILLUSION", "A passing test is the illusion agreeing with itself."),
    ("02", "THE RELEASE", "Ask what it would take to make it fail, and then look."),
    ("03", "THE BREAKER STANDS APART", "The caster cannot be the one who breaks the spell."),
    ("04", "WHAT THE SEAL REVEALS", "Knowing where your sight ends is also a kind of sight."),
    ("05", "BREAK ONE YOURSELF", "Correct is not what you accept. It is what survives being questioned."),
]


def chapter(num: str, kicker: str, line: str) -> Svg:
    W, H = 1280, 124
    s = Svg(W, H, f"{num} // {kicker}", line)
    s.defs.append(
        f'<clipPath id="round"><rect width="{W}" height="{H}" rx="14"/></clipPath>'
        f'<radialGradient id="glow"><stop offset="0" stop-color="{RED}" stop-opacity=".22"/>'
        f'<stop offset="1" stop-color="{RED}" stop-opacity="0"/></radialGradient>'
    )
    s.add('<g clip-path="url(#round)">')
    s.add(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
    s.add(f'<circle cx="84" cy="62" r="110" fill="url(#glow)"/>')
    s.text(44, 86, num, "osw7", 60, RED)
    s.add(f'<rect x="136" y="30" width="2" height="64" fill="{RED_DARK}"/>')
    s.text(164, 52, f"// {kicker}", "mono5", 14, RED_BRIGHT, ls=3)
    s.text(164, 88, line, "interi", 25, "#E4E4E7")
    s.text(W - 44, 84, "解", "jp", 40, RED_DARK, anchor="end")
    s.add("</g>")
    s.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="14" fill="none" stroke="{LINE}"/>')
    return s


def node(s: Svg, x, y, w, h, tag, title, subs, *, hot=False) -> None:
    s.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{"#160909" if hot else FRAME}" '
          f'stroke="{RED_DARK if hot else LINE}"/>')
    s.text(x + 18, y + 28, tag, "mono5", 11, RED_BRIGHT, ls=2)
    s.text(x + 18, y + 56, title, "inter6", 19, ZINC1)
    for i, sub in enumerate(subs):
        s.text(x + 18, y + 80 + i * 19, sub, "mono5", 12, ZINC4)


def arrow(s: Svg, d: str, *, dashed=False) -> None:
    dash = ' stroke-dasharray="4 5"' if dashed else ""
    s.add(f'<path d="{d}" fill="none" stroke="{RED}" stroke-width="1.6" marker-end="url(#tip)"{dash}/>')


def pipeline() -> Svg:
    W, H = 1280, 420
    s = Svg(
        W, H,
        "How a verification runs",
        "The caster (an AI or an author) submits an artifact and a spec with POST /v1/verifications. "
        "The breaker runs apart from it in a sealed sandbox with fresh namespaces, no network, a read-only "
        "rootfs and a digest-pinned toolchain: the API validates and limits the request, an engine "
        "(Z3, OpenJML, OPA, sqlglot) decides, and every counterexample is replayed independently. "
        "The result is a verdict report, and a CI gate turns it into exit code 0, 1 or 2.",
    )
    s.defs.append(
        f'<clipPath id="round"><rect width="{W}" height="{H}" rx="18"/></clipPath>'
        f'<pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse">'
        f'<circle cx="1" cy="1" r="1" fill="#141418"/></pattern>'
        f'<marker id="tip" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
        f'<path d="M0 0 L10 5 L0 10 z" fill="{RED}"/></marker>'
    )
    s.add('<g clip-path="url(#round)">')
    s.add(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
    s.add(f'<rect x="302" width="{W - 302}" height="{H}" fill="{PANEL}"/>')
    s.add(f'<rect x="302" width="{W - 302}" height="{H}" fill="url(#dots)"/>')
    s.add(f'<rect x="300" width="2" height="356" fill="{RED_DARK}"/>')

    s.text(40, 54, "// THE CASTER", "mono5", 13, ZINC4, ls=3)
    s.text(340, 54, "// THE BREAKER", "mono5", 13, RED_BRIGHT, ls=3)
    s.text(W - 40, 54, "never the same hand", "interi", 15, ZINC5, anchor="end")

    node(s, 32, 136, 204, 124, "INPUT", "Artifact + spec", ["SQL · Java · Rego", "Terraform · JSON · YAML"])
    s.text(32, 296, "generated by an AI,", "inter4", 14, ZINC5)
    s.text(32, 316, "or written by you", "inter4", 14, ZINC5)

    # the sealed run
    sx, sy, sw, sh = 404, 96, 588, 232
    s.add(f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="10" fill="none" stroke="{RED_DARK}" '
          f'stroke-width="1.5" stroke-dasharray="6 6"/>')
    s.add(f'<rect x="{sx + 16}" y="{sy - 10}" width="330" height="20" fill="{PANEL}"/>')
    s.text(sx + 24, sy + 5, "SEALED RUN · fresh namespaces per job", "mono5", 12, RED_SOFT, ls=1)
    nw, ny, nh = 168, 136, 124
    xs = [sx + 20, sx + 20 + nw + 22, sx + 20 + 2 * (nw + 22)]
    node(s, xs[0], ny, nw, nh, "01 ADMIT", "KAI API", ["validate · limit", "cache · route"])
    node(s, xs[1], ny, nw, nh, "02 DECIDE", "Engine", ["Z3 · OpenJML", "OPA · sqlglot"])
    node(s, xs[2], ny, nw, nh, "03 REPLAY", "Witness audit", ["every counter-", "example re-run"], hot=True)
    s.text(sx + 24, sy + sh - 18, "no network  ·  read-only rootfs  ·  digest-pinned toolchain", "mono5", 12, ZINC5)

    vx, vw = 1034, 206
    node(s, vx, 96, vw, 124, "REPORT", "Verdict", ["PROVEN · VIOLATED", "INCONCLUSIVE · …"], hot=True)
    node(s, vx, 252, vw, 76, "CI GATE", "exit 0 / 1 / 2", [])

    mid = ny + nh / 2
    arrow(s, f"M236 {mid} H{xs[0] - 4}")
    gw = mono_w("POST /v1/verifications", 11) + 20
    s.add(f'<rect x="{301 - gw / 2:.1f}" y="{mid - 12}" width="{gw:.1f}" height="24" rx="12" fill="{FRAME}" stroke="{RED_DARK}"/>')
    s.text(301, mid + 4, "POST /v1/verifications", "mono5", 11, ZINC3, anchor="middle")
    arrow(s, f"M{xs[0] + nw} {mid} H{xs[1] - 4}")
    arrow(s, f"M{xs[1] + nw} {mid} H{xs[2] - 4}")
    arrow(s, f"M{xs[2] + nw} {mid} H{vx - 20} V158 H{vx - 4}")
    arrow(s, f"M{vx + vw / 2} 220 V{252 - 4}")

    path = f"M236 {mid} H{xs[2] + nw} H{vx - 20} V158 H{vx + vw / 2} V290"
    s.css.append(
        f".runner{{offset-path:path('{path}');offset-rotate:0deg;animation:run 6s linear infinite both}}"
        "@keyframes run{0%{offset-distance:0%;opacity:0}6%{opacity:1}92%{opacity:1}100%{offset-distance:100%;opacity:0}}"
    )
    reduced_motion(s)
    s.add(f'<circle class="a runner" r="5" fill="{RED_BRIGHT}" opacity="0"/>')

    s.add(f'<rect x="40" y="356" width="{W - 80}" height="1" fill="{LINE}"/>')
    s.text(40, 390, "Every counterexample is replayed independently before it is reported.", "inter4", 16, ZINC3)
    s.text(W - 40, 390, "Even the breaker has to show its work.", "interi", 16, RED_SOFT, anchor="end")
    s.add("</g>")
    s.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="none" stroke="{LINE}"/>')
    return s


def wrap(text: str, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        if cur and len(cur) + 1 + len(word) > width:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    return lines + [cur]


def verdicts() -> Svg:
    tiles = [
        ("PROVEN", "There was no illusion.", "Holds for every input within the stated scope."),
        ("VIOLATED", "The seam is visible.", "One concrete, replayed input where the code betrays its spec."),
        ("CHECKED_INSTANCE", "Real, and only this.", "This config, plan or policy input is checked. No claim beyond it."),
        ("INCONCLUSIVE", "Sight ran out.", "KAI looked, could not see through this one, and says so."),
        ("UNSUPPORTED", "Outside its sight.", "KAI declines instead of casting an illusion of its own."),
    ]
    W, H, pad, gap = 1280, 252, 0, 16
    tw = (W - 2 * pad - 4 * gap) / 5
    s = Svg(W, H, "What the seal reveals",
            " ".join(f"{v}: {a} {b}" for v, a, b in tiles))
    for i, (v, head, body) in enumerate(tiles):
        x = pad + i * (tw + gap)
        hot = v == "VIOLATED"
        s.add(f'<rect x="{x + .5:.1f}" y=".5" width="{tw - 1:.1f}" height="{H - 1}" rx="12" '
              f'fill="{"#160909" if hot else BG}" stroke="{RED_DARK if hot else LINE}"/>')
        pw = mono_w(v, 13, 1) + 22
        px, py = x + 20, 24
        if hot:
            s.add(f'<rect x="{px:.1f}" y="{py}" width="{pw:.1f}" height="26" rx="4" fill="{RED}"/>')
            fill = "#FFFFFF"
        elif v == "PROVEN":
            s.add(f'<rect x="{px + .5:.1f}" y="{py + .5}" width="{pw:.1f}" height="25" rx="4" fill="none" stroke="{ZINC1}"/>')
            fill = ZINC1
        else:
            dash = ' stroke-dasharray="3 3"' if v == "INCONCLUSIVE" else ""
            s.add(f'<rect x="{px + .5:.1f}" y="{py + .5}" width="{pw:.1f}" height="25" rx="4" fill="none" '
                  f'stroke="#3F3F46"{dash}/>')
            fill = ZINC4
        s.text(f"{px + 11:.1f}", py + 18, v, "mono7", 13, fill, ls=1)
        s.text(f"{px:.1f}", 100, head, "inter6", 19, RED_SOFT if hot else ZINC1)
        for j, line in enumerate(wrap(body, 26)):
            s.text(f"{px:.1f}", 136 + j * 22, line, "inter4", 15, ZINC3 if hot else ZINC4)
        s.text(f"{px:.1f}", H - 24, f"0{i + 1}", "mono5", 12, RED_DARK if not hot else RED, ls=2)
    return s


CREED = [
    "Every illusion is built from what you already believe.",
    "A passing test is the illusion agreeing with itself.",
    "Correct is not what you accept. It is what survives being questioned.",
    "The caster cannot be the one who breaks the spell.",
    "Show the seam, or say you could not find it. Never pretend there was none.",
    "Knowing where your sight ends is also a kind of sight.",
]


def creed() -> Svg:
    W, H = 1280, 560
    s = Svg(W, H, "The creed", " ".join(CREED) + " AI generates. KAI verifies. Break the illusion of correctness.")
    s.defs.append(
        f'<clipPath id="round"><rect width="{W}" height="{H}" rx="18"/></clipPath>'
        f'<radialGradient id="glow"><stop offset="0" stop-color="{RED}" stop-opacity=".26"/>'
        f'<stop offset="1" stop-color="{RED}" stop-opacity="0"/></radialGradient>'
        '<filter id="blur" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="8"/></filter>'
    )
    s.add('<g clip-path="url(#round)">')
    s.add(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
    s.add(f'<rect x="352" width="{W - 352}" height="430" fill="{PANEL}"/>')
    s.add(f'<rect x="350" width="2" height="430" fill="{RED_DARK}"/>')
    s.add(f'<circle cx="176" cy="210" r="200" fill="url(#glow)"/>')
    s.text(176, 280, "解", "jp", 200, RED, anchor="middle", extra=' filter="url(#blur)" opacity=".5"')
    s.text(176, 280, "解", "jp", 200, RED, anchor="middle")
    s.text(176, 336, "KAI · RELEASE", "osw5", 22, ZINC4, anchor="middle", ls=6)

    s.text(400, 70, "// THE CREED", "mono5", 14, RED_BRIGHT, ls=3)
    s.css.append(
        ".line{animation:rise .9s ease-out both}"
        "@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}"
    )
    reduced_motion(s)
    for i, line in enumerate(CREED):
        y = 126 + i * 50
        s.add(f'<g class="a line" style="animation-delay:{0.3 + i * 0.35:.2f}s">')
        s.text(400, y, f"0{i + 1}", "mono5", 13, RED, ls=1)
        s.text(444, y, line, "inter4", 20, ZINC1 if i in (1, 4) else ZINC3)
        s.add("</g>")

    s.add(f'<rect x="0" y="430" width="{W}" height="1" fill="{LINE}"/>')
    s.text(48, 484, "AI GENERATES. KAI VERIFIES.", "mono7", 26, ZINC1, ls=1)
    s.text(48, 520, "Break the illusion of correctness.", "inter4", 18, RED_SOFT)
    s.text(W - 48, 520, "// EVIDENCE, NOT ASSUMPTIONS", "mono5", 13, ZINC5, anchor="end", ls=2)
    s.add("</g>")
    s.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="none" stroke="{LINE}"/>')
    return s


def main() -> None:
    builds = [("kai-hero", hero), ("kai-catch", catch), ("kai-pipeline", pipeline), ("kai-verdicts", verdicts),
              ("kai-divider", divider), ("kai-creed", creed)]
    builds += [(f"kai-ch{n}", lambda n=n, k=k, l=l: chapter(n, k, l)) for n, k, l in CHAPTERS]
    for name, build in builds:
        path = OUT / f"{name}.svg"
        path.write_text(build().render(), encoding="utf-8", newline="\n")
        print(f"{path.relative_to(OUT.parent.parent)}  {path.stat().st_size / 1024:.1f} KiB")


if __name__ == "__main__":
    main()
