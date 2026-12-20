#!/usr/bin/env python3
"""Build a self-contained, zero-CDN standalone HTML copy of the KAI interactive architecture guide.

Usage:
    python scripts/build_arch_doc.py
Output:
    docs/KAI_INTERACTIVE_ARCHITECTURE.html
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = ROOT / "tools" / "workbench" / "static"
DATA_PATH = STATIC_DIR / "architecture_data.json"
CSS_PATH = STATIC_DIR / "architecture.css"
JS_PATH = STATIC_DIR / "architecture.js"
OUT_PATH = ROOT / "docs" / "KAI_INTERACTIVE_ARCHITECTURE.html"


def build_html() -> str:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    # Escape "</" so embedded JSON strings cannot prematurely terminate <script>.
    safe_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    arch_css = CSS_PATH.read_text(encoding="utf-8")
    arch_js = JS_PATH.read_text(encoding="utf-8")

    return f"""<!DOCTYPE html>
<html lang="en" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>KAI — Interactive Architecture &amp; Verifier Guide</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #F6F4F0;
      --surface: #FFFFFF;
      --surface-2: #EFECE6;
      --surface-3: #FAF8F5;
      --code-bg: #FAF9F7;
      --border: #DDD8CE;
      --text: #141418;
      --muted: #5C5C66;
      --primary: #27272A;
      --action: #18181B;
      --tint: #EAE7E0;
      --green: #047857;
      --green-bg: #E6F7F0;
      --blue: #1D4ED8;
      --blue-bg: #EAF2FF;
      --red: #B91C1C;
      --red-bg: #FEF2F2;
      --amber: #92400E;
      --amber-bg: #FFF6E0;
      --mono: "Cascadia Mono", "SFMono-Regular", Consolas, "Liberation Mono", monospace;
    }}
    html.dark {{
      color-scheme: dark;
      --bg: #09090C;
      --surface: #0F0F13;
      --surface-2: #18181E;
      --surface-3: #0C0C10;
      --code-bg: #050507;
      --border: #27272A;
      --text: #F4F4F5;
      --muted: #A1A1AA;
      --primary: #D4D4D8;
      --action: #F4F4F5;
      --tint: #1B1B22;
      --green: #4ADE80;
      --green-bg: #0D2618;
      --blue: #93C5FD;
      --blue-bg: #122138;
      --red: #E06C75;
      --red-bg: #170C0D;
      --amber: #FBBF24;
      --amber-bg: #261B0A;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font: 14px/1.55 "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Arial, sans-serif;
    }}
    .standalone-bar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 12px 24px;
      background: #050507;
      color: #F4F4F5;
      border-bottom: 1px solid #331616;
    }}
    .standalone-brand {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      letter-spacing: .1em;
    }}
    .standalone-brand small {{
      display: block;
      font: 600 9px var(--mono);
      letter-spacing: .14em;
      color: #A1A1AA;
    }}
    .standalone-theme {{
      padding: 6px 12px;
      border-radius: 6px;
      border: 1px solid #27272A;
      background: #141418;
      color: #F4F4F5;
      font: 600 12px var(--mono);
      cursor: pointer;
    }}
    .standalone-wrap {{
      max-width: 1320px;
      margin: 0 auto;
      padding: 24px 18px 48px;
    }}
    {arch_css}
  </style>
</head>
<body>
  <header class="standalone-bar">
    <div class="standalone-brand">
      <svg width="30" height="30" viewBox="0 0 34 34" fill="none" aria-hidden="true">
        <rect x="1.5" y="1.5" width="31" height="31" rx="6" fill="#140909" stroke="#7F1D1D" stroke-width="1.5"/>
        <text x="17" y="24" text-anchor="middle" fill="#DC2626" font-family="'Noto Serif JP','Yu Mincho','MS PMincho',Georgia,serif" font-size="20" font-weight="700">解</text>
      </svg>
      <div>KAI<small>GENJUTSU BREAKER · OFFLINE ARCHITECTURE GUIDE</small></div>
    </div>
    <button type="button" class="standalone-theme" id="standalone-theme-btn">Light theme</button>
  </header>
  <main class="standalone-wrap">
    <div id="arch-root"></div>
  </main>
  <script>window.KAI_ARCH_DATA = {safe_json};</script>
  <script>{arch_js}</script>
  <script>
    (function () {{
      var btn = document.getElementById("standalone-theme-btn");
      btn.addEventListener("click", function () {{
        var dark = document.documentElement.classList.toggle("dark");
        btn.textContent = dark ? "Light theme" : "Dark theme";
      }});
      if (window.KaiArchitecture && typeof window.KaiArchitecture.init === "function") {{
        window.KaiArchitecture.init();
      }}
    }})();
  </script>
</body>
</html>
"""


def main() -> int:
    OUT_PATH.write_text(build_html(), encoding="utf-8")
    print(f"WROTE {OUT_PATH} ({OUT_PATH.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
