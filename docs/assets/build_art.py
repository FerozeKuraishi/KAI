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

FONTS = {  # css class -> (Google Fonts family, weight)
    "osw7": ("Oswald", 700),
    "osw5": ("Oswald", 500),
    "mono7": ("JetBrains Mono", 700),
    "mono5": ("JetBrains Mono", 500),
    "inter4": ("Inter", 400),
    "inter6": ("Inter", 600),
    "jp": ("Noto Serif JP", 900),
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
            family, weight = FONTS[cls]
            data = fetch_font(family, weight, "".join(sorted(chars)))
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


def fetch_font(family: str, weight: int, chars: str) -> str:
    q = urllib.parse.urlencode({"family": f"{family}:wght@{weight}", "text": chars})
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
    s.text(622, 354, "5 passed in 0.42s", "mono5", 15, ZINC4)
    s.text(1196, 354, "the illusion", "inter4", 14, ZINC6, anchor="end")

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


def footer() -> Svg:
    W, H = 1280, 200
    s = Svg(W, H, "AI generates. KAI verifies.", "AI generates. KAI verifies. Break the illusion of correctness.")
    s.defs.append(
        f'<clipPath id="round"><rect width="{W}" height="{H}" rx="18"/></clipPath>'
        f'<radialGradient id="glow"><stop offset="0" stop-color="{RED}" stop-opacity=".25"/>'
        f'<stop offset="1" stop-color="{RED}" stop-opacity="0"/></radialGradient>'
    )
    s.add('<g clip-path="url(#round)">')
    s.add(f'<rect width="{W}" height="{H}" fill="{BG}"/>')
    s.add(f'<circle cx="96" cy="100" r="120" fill="url(#glow)"/>')
    s.text(52, 134, "解", "jp", 88, RED)
    s.add(f'<rect x="168" y="58" width="2" height="84" fill="{RED_DARK}"/>')
    s.text(196, 96, "AI GENERATES. KAI VERIFIES.", "mono7", 28, ZINC1, ls=1)
    s.text(196, 134, "Break the illusion of correctness.", "inter4", 20, RED_SOFT)
    s.text(W - 52, 134, "// KAI · THE GENJUTSU BREAKER", "mono5", 13, ZINC6, anchor="end", ls=2)
    s.add("</g>")
    s.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="18" fill="none" stroke="{LINE}"/>')
    return s


def main() -> None:
    for name, build in (("kai-hero", hero), ("kai-catch", catch), ("kai-divider", divider), ("kai-footer", footer)):
        path = OUT / f"{name}.svg"
        path.write_text(build().render(), encoding="utf-8", newline="\n")
        print(f"{path.relative_to(OUT.parent.parent)}  {path.stat().st_size / 1024:.1f} KiB")


if __name__ == "__main__":
    main()
