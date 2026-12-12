"""Design system: semantic tokens, global CSS, and the Plotly chart style.

The product ships one light theme (see .streamlit/config.toml). A dark palette is kept only so
the page stays legible if a viewer forces Streamlit's built-in dark mode from its menu.

Composition rules
- The canvas is the page. Content is grouped into *sections* (a hairline rule and a title),
  not boxes. Bordered *panels* are reserved for drawers, action rails, and forms.
- One accent (blue) marks interaction and selection; risk colours mark risk only,
  and are always paired with a text label.
- Every colour comes from the tokens below; text/background pairs meet WCAG AA (≥ 4.5:1).

Streamlit hooks: `st.container(key=...)` renders the documented `st-key-<key>` class; the CSS
below targets those classes and a small set of stable `data-testid` attributes.
"""
from __future__ import annotations

import streamlit as st

PALETTES = {
    "light": {
        # surfaces
        "bg": "#ffffff", "surface": "#ffffff", "surface_2": "#f7f9fb", "panel": "#fbfcfd", "muted_bg": "#f1f4f8",
        "border": "#e4e8ee", "border_strong": "#d3d9e2", "grid": "#eef1f5",
        # text
        "text": "#0f1b33", "text_2": "#475467", "text_3": "#667085",
        # accent
        "accent": "#2563eb", "accent_soft": "#eaf1fe", "accent_ink": "#1d4ed8", "focus": "rgba(37,99,235,.25)",
        "shadow": "0 1px 2px rgba(15,27,51,.05)", "shadow_lg": "0 12px 32px rgba(15,27,51,.12), 0 2px 6px rgba(15,27,51,.06)",
        # navigation chrome
        "nav_bg": "#f7f9fb", "nav_text": "#33405a", "nav_icon": "#7a8499", "nav_hover": "#ebeff5", "nav_active": "#e6eefd",
        # risk: solid (marks), ink (text on tint), bg (tint)
        "risk": {"LOW": "#1a7f4b", "MEDIUM": "#c48a1c", "HIGH": "#d4631c", "CRITICAL": "#c9344b"},
        "risk_ink": {"LOW": "#146c3f", "MEDIUM": "#7d5200", "HIGH": "#a0430b", "CRITICAL": "#a8233a"},
        "risk_bg": {"LOW": "#e6f5ec", "MEDIUM": "#fcf1d6", "HIGH": "#fdebde", "CRITICAL": "#fce8eb"},
        "contrib_pos": "#c9344b", "contrib_neg": "#0e8a9e",
        "seq": ["#eef4ff", "#c9dafc", "#93b4f6", "#4f83ea", "#1d4ed8"],
        "series": ["#2563eb", "#0e8a9e", "#c48a1c", "#1a7f4b", "#c9344b", "#8792a2"],
    },
    "dark": {
        "bg": "#0f1219", "surface": "#151922", "surface_2": "#131720", "panel": "#151922", "muted_bg": "#1b202b",
        "border": "#262c38", "border_strong": "#353c4a", "grid": "#1d222c",
        "text": "#e6e8ee", "text_2": "#a8afbd", "text_3": "#8a93a3",
        "accent": "#6b9bf5", "accent_soft": "#18264a", "accent_ink": "#a9c4fa", "focus": "rgba(107,155,245,.35)",
        "shadow": "0 1px 2px rgba(0,0,0,.35)", "shadow_lg": "0 16px 40px rgba(0,0,0,.5), 0 2px 8px rgba(0,0,0,.35)",
        "nav_bg": "#0b0e14", "nav_text": "#c3c8d4", "nav_icon": "#7d8597", "nav_hover": "#161a23", "nav_active": "#17233f",
        "risk": {"LOW": "#3fb37a", "MEDIUM": "#d6a536", "HIGH": "#e8803f", "CRITICAL": "#ef5d72"},
        "risk_ink": {"LOW": "#7fdcaa", "MEDIUM": "#f0c869", "HIGH": "#f6a776", "CRITICAL": "#f8a0ad"},
        "risk_bg": {"LOW": "#12281d", "MEDIUM": "#2b2311", "HIGH": "#2f1d12", "CRITICAL": "#331820"},
        "contrib_pos": "#ef5d72", "contrib_neg": "#3cc4d9",
        "seq": ["#14203a", "#1f3a6e", "#2f5bb0", "#4f83ea", "#a9c4fa"],
        "series": ["#6b9bf5", "#3cc4d9", "#d6a536", "#3fb37a", "#ef5d72", "#8a93a3"],
    },
}

# Badge tone per status/priority label: a risk level, "ACCENT", or None (neutral).
STATUS_TONE = {
    "Pending": "MEDIUM", "Escalated": "CRITICAL", "Reviewed": "LOW", "Closed": None,  # alerts
    "Open": "ACCENT", "Investigating": "MEDIUM", "Resolved": "LOW",  # cases
    "Low": "LOW", "Medium": "MEDIUM", "High": "HIGH", "Critical": "CRITICAL",  # case priority
}


def mode() -> str:
    try:
        kind = st.context.theme.type
    except AttributeError:
        kind = None
    return "dark" if kind == "dark" else "light"


def palette() -> dict:
    return PALETTES[mode()]


def _tokens(p: dict) -> str:
    names = {k: v for k, v in p.items() if isinstance(v, str)}
    css = " ".join(f"--{k.replace('_', '-')}:{v};" for k, v in names.items())
    css += " ".join(f" --risk-{k.lower()}:{v}; --risk-{k.lower()}-ink:{p['risk_ink'][k]}; --risk-{k.lower()}-bg:{p['risk_bg'][k]};"
                    for k, v in p["risk"].items())
    return css


def inject_css() -> None:
    p = palette()
    css = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
:root {{ {_tokens(p)} }}

/* ---------- Base ---------- */
html, body, .stApp {{ font-feature-settings:"cv11","ss01","tnum" 0; -webkit-font-smoothing:antialiased; }}
.stApp {{ background:var(--bg); color:var(--text); }}
[data-testid="stAppDeployButton"], [data-testid="stStatusWidget"], [data-testid="stDecoration"] {{ display:none; }}
header[data-testid="stHeader"] {{ background:transparent; height:2.6rem; }}
[data-testid="stMainBlockContainer"] {{ max-width:1440px; padding:.4rem 2.5rem 4.5rem; }}
[data-testid="stMain"] [data-testid="stVerticalBlock"] {{ gap:.85rem; }}
h1, h2, h3, h4 {{ letter-spacing:-0.012em; color:var(--text); }}
.mono, code {{ font-family:'JetBrains Mono', ui-monospace, monospace !important; font-size:.92em; }}
.num {{ font-variant-numeric:tabular-nums; }}
a {{ color:var(--accent-ink); }}
*:focus-visible {{ outline:2px solid var(--accent) !important; outline-offset:2px; box-shadow:0 0 0 4px var(--focus) !important; }}
.material-symbols-rounded, .airm-icon {{ font-family:'Material Symbols Rounded'; font-weight:normal; font-style:normal; line-height:1;
  letter-spacing:normal; text-transform:none; white-space:nowrap; -webkit-font-feature-settings:'liga'; }}

/* ---------- Sidebar ---------- */
[data-testid="stSidebar"] {{ background:var(--nav-bg); border-right:1px solid var(--border); }}
[data-testid="stSidebarUserContent"] {{ padding:.2rem .55rem 1rem; }}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{ gap:.1rem; }}
[data-testid="stSidebar"] [data-testid="stPageLink"] {{ margin:0; }}
[data-testid="stSidebar"] .stMarkdown div {{ margin-bottom:0 !important; }}  /* Streamlit pulls markdown blocks up by -1rem */
[data-testid="stSidebar"] [class*="st-key-navlink-alerts"] a {{ padding-right:44px; }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] {{ padding:2px 10px; border-radius:6px; margin:0; min-height:31px; transition:background .12s; }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"]:hover {{ background:var(--nav-hover); }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] p {{ color:var(--nav-text); font-size:13px; font-weight:500; }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] span[data-testid="stIconMaterial"] {{ color:var(--nav-icon); font-size:18px; }}
.airm-brand {{ display:flex; align-items:center; gap:10px; padding:4px 6px 14px; }}
.airm-brand-mark {{ width:28px; height:28px; border-radius:7px; background:var(--accent); position:relative; flex:none; }}
.airm-brand-mark:before {{ content:""; position:absolute; inset:7px; border:2px solid #fff; border-radius:3px; transform:rotate(45deg); }}
.airm-brand-name {{ color:var(--text); font-weight:650; font-size:14px; line-height:1.15; letter-spacing:-.01em; }}
.airm-brand-sub {{ color:var(--text-3); font-size:11.5px; }}
.airm-nav-label {{ color:var(--text-3); font-size:11px; font-weight:600; letter-spacing:.06em; text-transform:uppercase; padding:14px 10px 4px; }}
.airm-nav-active {{ display:flex; align-items:center; gap:10px; padding:2px 10px; border-radius:6px; background:var(--nav-active);
  color:var(--accent-ink); font-size:13px; font-weight:600; min-height:31px; }}
.airm-nav-active .airm-icon {{ font-size:18px; color:var(--accent); }}
.airm-nav-text {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; }}
.airm-nav-count {{ flex:none; margin-left:auto; background:var(--risk-critical-bg); color:var(--risk-critical-ink); border-radius:999px;
  font-size:11px; padding:0 7px; line-height:18px; font-weight:600; font-variant-numeric:tabular-nums; }}
[data-testid="stSidebar"] [class*="st-key-navlink-alerts"] a {{ position:relative; }}
.airm-user {{ display:flex; gap:10px; align-items:center; padding:14px 6px 8px; border-top:1px solid var(--border); margin-top:18px; }}
.airm-avatar {{ width:30px; height:30px; border-radius:50%; background:var(--accent-soft); color:var(--accent-ink); display:grid; place-items:center;
  font-size:11.5px; font-weight:650; flex:none; }}
.airm-user-name {{ color:var(--text); font-size:13px; font-weight:600; line-height:1.2; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.airm-user-email {{ color:var(--text-3); font-size:11.5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:170px; }}
[data-testid="stSidebar"] .stButton button {{ background:transparent; min-height:32px; font-size:13px; }}

/* ---------- Top bar & page header ---------- */
div[class*="st-key-topbar"] {{ border-bottom:1px solid var(--border); padding:2px 0 10px; margin-bottom:6px; }}
div[class*="st-key-topbar"] [data-testid="stTextInput"] input {{ height:34px; }}
div[class*="st-key-topbar"] [data-testid="InputInstructions"] {{ display:none; }}
.airm-crumbs {{ color:var(--text-3); font-size:13px; display:flex; align-items:center; gap:6px; }}
.airm-crumbs b {{ color:var(--text); font-weight:600; }}
.airm-crumbs .sep {{ color:var(--border-strong); }}
.airm-page-head {{ margin:10px 0 4px; }}
.airm-page-head .eyebrow {{ font-size:12px; font-weight:600; color:var(--accent-ink); letter-spacing:.02em; margin-bottom:4px; }}
.airm-page-head h1 {{ font-size:22px; font-weight:650; margin:0; padding:0; color:var(--text); line-height:1.3; letter-spacing:-.018em; }}
.airm-page-head p {{ color:var(--text-2); margin:3px 0 0; font-size:13.5px; max-width:760px; }}
.airm-divider {{ height:1px; background:var(--border); margin:0; }}

/* ---------- Sections (ruled, not boxed) & panels ---------- */
[data-testid="stMain"] .stMarkdown:has(.airm-page-head, .airm-card-title, .airm-section, .airm-kpi-label, .airm-flow, .airm-explain-grid,
  .airm-demo-meta, .airm-result) div {{ margin-bottom:0 !important; }}
div[class*="st-key-card-"] {{ border-top:1px solid var(--border); padding-top:16px; gap:.6rem; }}
div[class*="st-key-panel-"] {{ background:var(--panel); border:1px solid var(--border); border-radius:12px; padding:18px 20px; gap:.7rem; }}
.airm-card-title {{ font-size:14px; font-weight:600; color:var(--text); margin:0; letter-spacing:-.005em; }}
.airm-card-sub {{ font-size:12.5px; color:var(--text-3); margin:2px 0 4px; }}
.airm-section {{ display:flex; align-items:baseline; gap:10px; margin:22px 0 2px; }}
.airm-section h3 {{ font-size:16px; font-weight:600; margin:0; padding:0; color:var(--text); }}
.airm-scope {{ display:inline-flex; align-items:center; gap:6px; font-size:11.5px; font-weight:500; color:var(--text-2);
  background:var(--muted-bg); border-radius:6px; padding:1px 8px; }}
.airm-scope.model {{ color:var(--accent-ink); background:var(--accent-soft); }}
.airm-scope i {{ width:6px; height:6px; border-radius:50%; background:currentColor; display:inline-block; opacity:.75; }}

/* ---------- Metric strips (static HTML and clickable) ---------- */
.airm-strip {{ display:grid; grid-template-columns:repeat(var(--cols), minmax(0,1fr)); border-top:1px solid var(--border);
  border-bottom:1px solid var(--border); margin:2px 0 6px; }}
.airm-metric {{ padding:14px 20px 14px; border-left:1px solid var(--border); min-width:0; }}
.airm-metric:first-child {{ border-left:0; padding-left:2px; }}
.airm-metric-label, .airm-kpi-label {{ font-size:12.5px; color:var(--text-2); font-weight:500; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;
  display:flex; align-items:center; gap:7px; }}
.airm-kpi-label span {{ min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.airm-kpi-label i {{ width:7px; height:7px; border-radius:2px; display:inline-block; flex:none; }}
.airm-metric-value, .airm-kpi-value {{ font-size:22px; font-weight:600; color:var(--text); margin-top:3px; letter-spacing:-.02em;
  font-variant-numeric:tabular-nums; line-height:1.25; }}
.airm-metric-value small {{ font-size:13px; color:var(--text-3); font-weight:500; margin-left:3px; }}
.airm-metric-note, .airm-kpi-note {{ font-size:12px; color:var(--text-3); margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
div[class*="st-key-kpistrip-"] {{ border-top:1px solid var(--border); border-bottom:1px solid var(--border); gap:0; margin:2px 0 6px; }}
div[class*="st-key-kpistrip-"] [data-testid="stHorizontalBlock"] {{ gap:0; }}
div[class*="st-key-kpistrip-"] [data-testid="stColumn"] {{ border-left:1px solid var(--border); padding:13px 20px 10px; min-width:0; }}
div[class*="st-key-kpistrip-"] [data-testid="stColumn"]:first-child {{ border-left:0; padding-left:2px; }}
div[class*="st-key-kpistrip-"] [data-testid="stVerticalBlock"] {{ gap:0; }}
div[class*="st-key-kpistrip-"] .stMarkdown div {{ margin-bottom:0 !important; }}
div[class*="st-key-kpistrip-"] .stButton {{ margin-top:6px; }}
div[class*="st-key-kpistrip-"] .stButton button {{ padding:0; min-height:20px; font-size:12.5px; color:var(--accent-ink); font-weight:500; }}
div[class*="st-key-kpistrip-"] .stButton button:hover {{ text-decoration:underline; }}
@media (max-width: 1100px) {{
  .airm-strip {{ grid-template-columns:repeat(min(var(--cols),3), minmax(0,1fr)); }}
  .airm-metric:nth-child(4) {{ border-left:0; padding-left:2px; }} .airm-metric:nth-child(n+4) {{ border-top:1px solid var(--border); }}
}}

/* ---------- Workflow steps (where this page sits in the fraud workflow) ---------- */
.airm-flow {{ display:flex; align-items:center; gap:6px; flex-wrap:wrap; margin:6px 0 2px; }}
.airm-flow-step {{ display:inline-flex; align-items:center; gap:6px; font-size:12.5px; font-weight:500; color:var(--text-3);
  padding:3px 10px 3px 8px; border-radius:999px; border:1px solid var(--border); background:var(--surface); white-space:nowrap; }}
.airm-flow-step .airm-icon {{ font-size:15px; }}
.airm-flow-step.on {{ color:var(--accent-ink); background:var(--accent-soft); border-color:transparent; font-weight:600; }}
.airm-flow-arrow {{ color:var(--border-strong); font-size:12px; }}

/* ---------- Plain-language metric explainers ---------- */
.airm-explain-grid {{ display:grid; grid-template-columns:repeat(var(--cols), minmax(0,1fr)); border-top:1px solid var(--border);
  border-bottom:1px solid var(--border); margin:2px 0 6px; }}
.airm-explain {{ padding:14px 18px 14px; border-left:1px solid var(--border); min-width:0; }}
.airm-explain:first-child {{ border-left:0; padding-left:2px; }}
.airm-explain .label {{ font-size:12.5px; color:var(--text-2); font-weight:500; }}
.airm-explain .value {{ font-size:22px; font-weight:600; color:var(--text); margin-top:3px; letter-spacing:-.02em; font-variant-numeric:tabular-nums; }}
.airm-explain p {{ font-size:12.5px; color:var(--text-3); margin:4px 0 0; line-height:1.5; }}
@media (max-width: 1100px) {{ .airm-explain-grid {{ grid-template-columns:repeat(min(var(--cols),3), minmax(0,1fr)); }} }}

/* ---------- Demo scenarios ---------- */
div[class*="st-key-demo-"] .stButton button {{ height:auto; min-height:0; padding:10px 12px; justify-content:flex-start; text-align:left;
  white-space:normal; line-height:1.35; border-radius:10px; }}
div[class*="st-key-demo-"] .stButton button p {{ font-size:13px; font-weight:600; }}
.airm-demo-meta {{ font-size:11.5px; color:var(--text-3); margin:4px 2px 0; line-height:1.45; }}
.airm-demo-meta b {{ font-weight:600; }}

/* ---------- Risk result header ---------- */
.airm-result {{ display:flex; align-items:flex-end; gap:22px; flex-wrap:wrap; margin:4px 0 2px; }}
.airm-result .score {{ font-size:44px; font-weight:650; letter-spacing:-.03em; line-height:1; font-variant-numeric:tabular-nums; }}
.airm-result .score small {{ font-size:16px; color:var(--text-3); font-weight:500; margin-left:4px; letter-spacing:0; }}
.airm-result .facts {{ display:flex; flex-direction:column; gap:4px; font-size:13px; color:var(--text-2); }}
.airm-result .facts b {{ color:var(--text); font-weight:600; }}
.airm-why {{ margin:4px 0 0; padding:0; list-style:none; }}
.airm-why li {{ display:flex; gap:10px; align-items:baseline; padding:7px 0; border-bottom:1px solid var(--border); font-size:13.5px; color:var(--text-2); }}
.airm-why li:last-child {{ border-bottom:0; }}
.airm-why li b {{ color:var(--text); font-weight:600; }}
.airm-why .dir {{ flex:none; width:8px; height:8px; border-radius:50%; margin-top:5px; }}

/* ---------- Badges ---------- */
.airm-badge {{ display:inline-flex; align-items:center; gap:6px; padding:1px 8px; border-radius:6px; font-size:12px;
  font-weight:550; line-height:1.65; white-space:nowrap; }}
.airm-badge i {{ width:6px; height:6px; border-radius:50%; display:inline-block; }}
.airm-badge.neutral {{ background:var(--muted-bg); color:var(--text-2); }}

/* ---------- Key–value grids, recommendation, notes ---------- */
.airm-kv {{ display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:0; margin-top:4px; }}
.airm-kv > div {{ padding:9px 2px; border-bottom:1px solid var(--border); }}
.airm-kv > div:nth-child(odd) {{ padding-right:14px; }}
.airm-kv span {{ display:block; font-size:12px; color:var(--text-3); }}
.airm-kv b {{ display:block; font-size:14px; color:var(--text); font-weight:600; margin-top:1px; font-variant-numeric:tabular-nums; }}
.airm-reco {{ border-radius:8px; padding:11px 14px; margin:8px 0 2px; }}
.airm-reco-label {{ font-size:11px; font-weight:600; text-transform:uppercase; letter-spacing:.06em; }}
.airm-reco-title {{ font-size:14.5px; font-weight:600; margin-top:2px; color:var(--text); }}
.airm-reco p {{ margin:2px 0 0; font-size:13px; color:var(--text-2); }}
.airm-note {{ position:relative; font-size:12.5px; color:var(--text-2); background:var(--surface-2); border-radius:8px; padding:10px 12px 10px 36px;
  margin:14px 0 4px; line-height:1.55; }}
.airm-note:before {{ content:"info"; position:absolute; left:12px; top:10px; font-family:'Material Symbols Rounded'; font-size:17px; color:var(--text-3);
  line-height:1.2; }}
.airm-note b {{ color:var(--text); font-weight:600; }}

/* ---------- Empty states ---------- */
.airm-empty {{ text-align:center; padding:28px 20px 18px; }}
.airm-empty-icon {{ font-family:'Material Symbols Rounded'; font-size:26px; color:var(--text-3); line-height:1; width:44px; height:44px;
  display:inline-grid; place-items:center; border-radius:10px; background:var(--muted-bg); }}
.airm-empty h4 {{ font-size:14.5px; font-weight:600; margin:12px 0 4px; padding:0; color:var(--text); }}
.airm-empty p {{ font-size:13px; color:var(--text-2); margin:0 auto; max-width:420px; }}

/* ---------- Timeline, notes ---------- */
.airm-timeline {{ list-style:none; margin:2px 0 0; padding:0; }}
.airm-timeline li {{ position:relative; padding:0 0 13px 20px; font-size:13px; color:var(--text); line-height:1.45; }}
.airm-timeline li:before {{ content:""; position:absolute; left:2px; top:5px; width:8px; height:8px; border-radius:50%; background:var(--bg);
  border:2px solid var(--border-strong); box-sizing:border-box; }}
.airm-timeline li:after {{ content:""; position:absolute; left:5.5px; top:16px; bottom:2px; width:1px; background:var(--border); }}
.airm-timeline li:last-child:after {{ display:none; }}
.airm-timeline span {{ display:block; color:var(--text-3); font-size:12px; }}
.airm-notebox {{ border-bottom:1px solid var(--border); padding:10px 0; font-size:13.5px; color:var(--text); white-space:pre-wrap; word-break:break-word; line-height:1.5; }}
.airm-notebox span {{ display:block; color:var(--text-3); font-size:12px; margin-bottom:3px; white-space:normal; }}

/* ---------- Lists, meta, progress, comparison table ---------- */
.airm-list {{ margin:0; }}
.airm-row {{ display:flex; align-items:center; gap:10px; padding:10px 2px; border-top:1px solid var(--border); font-size:13px; color:var(--text); min-width:0; }}
.airm-row:first-child {{ border-top:0; }}
.airm-row .grow {{ flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.airm-row .sub {{ color:var(--text-3); font-size:12px; white-space:nowrap; }}
.airm-row .id {{ font-family:'JetBrains Mono', ui-monospace, monospace; font-size:12.5px; font-weight:500; color:var(--text); }}
.airm-meta {{ display:flex; flex-wrap:wrap; gap:4px 16px; font-size:12.5px; color:var(--text-3); margin:4px 0 2px; }}
.airm-meta b {{ color:var(--text-2); font-weight:500; }}
.airm-bulk {{ display:flex; align-items:center; gap:10px; font-size:13px; color:var(--text-2); }}
.airm-bulk b {{ color:var(--text); }}
.airm-progress {{ height:5px; border-radius:999px; background:var(--muted-bg); overflow:hidden; margin-top:6px; }}
.airm-progress > div {{ height:100%; border-radius:999px; background:var(--accent); }}
.airm-delta-up {{ color:var(--risk-low-ink); font-weight:600; }}
.airm-delta-down {{ color:var(--risk-critical-ink); font-weight:600; }}
.airm-status-dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; vertical-align:middle; }}
.airm-compare {{ width:100%; border-collapse:collapse; font-size:13px; font-variant-numeric:tabular-nums; }}
.airm-compare th {{ text-align:right; font-weight:500; color:var(--text-3); font-size:12px; padding:7px 8px; border-bottom:1px solid var(--border); }}
.airm-compare th:first-child, .airm-compare td:first-child {{ text-align:left; padding-left:0; }}
.airm-compare td {{ text-align:right; padding:8px; border-bottom:1px solid var(--border); color:var(--text); }}
.airm-compare tr:last-child td {{ border-bottom:0; }}
.airm-compare td.muted {{ color:var(--text-3); }}
.airm-caption {{ font-size:12px; color:var(--text-3); margin-top:2px; }}
.airm-rule {{ border-top:1px solid var(--border); margin:6px 0; height:0; }}
.stMarkdown:has(.airm-rule) div {{ margin-bottom:0 !important; }}
.airm-legend {{ display:flex; flex-wrap:wrap; gap:4px 14px; font-size:12px; color:var(--text-2); }}
.airm-legend i {{ display:inline-block; width:8px; height:8px; border-radius:2px; margin-right:6px; }}

/* ---------- Widgets ---------- */
.stButton button, .stDownloadButton button, [data-testid="stFormSubmitButton"] button, [data-testid="stPopover"] button {{
  font-weight:550; min-height:34px; box-shadow:var(--shadow); }}
button[kind="tertiary"], button[data-testid="stBaseButton-tertiary"] {{ box-shadow:none !important; }}
[data-testid="stBaseButton-primary"] {{ box-shadow:0 1px 2px rgba(0,0,0,.12), inset 0 1px 0 rgba(255,255,255,.12); }}
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label {{ font-size:12.5px; font-weight:500; color:var(--text-2); }}
[data-testid="stTabs"] [data-baseweb="tab-list"] {{ gap:22px; border-bottom:1px solid var(--border); }}
[data-testid="stTabs"] [data-baseweb="tab"] {{ padding:8px 0; font-weight:500; }}
[data-testid="stTabs"] [data-baseweb="tab"] p {{ font-size:13.5px; }}
[data-testid="stExpander"] details {{ border-radius:10px; background:var(--surface); border-color:var(--border); }}
[data-testid="stExpander"] summary p {{ font-size:13.5px; }}
[data-testid="stFileUploaderDropzone"] {{ background:var(--surface-2); border:1.5px dashed var(--border-strong); border-radius:12px; padding:28px; }}
[data-testid="stFileUploaderDropzone"]:hover {{ border-color:var(--accent); }}
[data-testid="stDataFrame"] {{ border-radius:10px; }}
[data-testid="stCaptionContainer"] {{ color:var(--text-3); }}
[data-testid="stSegmentedControl"] button p {{ font-size:13px; }}
div[role="dialog"] {{ border-radius:14px !important; box-shadow:var(--shadow-lg) !important; }}
[data-testid="stToast"] {{ border-radius:10px; box-shadow:var(--shadow-lg); }}
[data-testid="stAlertContainer"] {{ border-radius:10px; }}
[data-testid="stPopoverBody"] {{ border-radius:12px; box-shadow:var(--shadow-lg); }}
@media (max-width: 900px) {{ [data-testid="stMainBlockContainer"] {{ padding:.4rem 1.1rem 3rem; }} }}
</style>
"""
    st.html(css)


def plotly_layout(height: int = 280, **overrides) -> dict:
    """Shared chart frame: transparent background, horizontal gridlines only, quiet axes, tokenised hover labels."""
    p = palette()
    layout = dict(
        height=height,
        margin=dict(l=4, r=8, t=8, b=4),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, -apple-system, Segoe UI, sans-serif", size=12, color=p["text_3"]),
        hoverlabel=dict(bgcolor=p["surface"], bordercolor=p["border_strong"], font=dict(color=p["text"], size=12, family="Inter, sans-serif")),
        xaxis=dict(automargin=True, showgrid=False, zeroline=False, showline=True, linecolor=p["border"], ticks="", tickfont=dict(color=p["text_3"])),
        yaxis=dict(automargin=True, gridcolor=p["grid"], zeroline=False, showline=False, ticks="", tickfont=dict(color=p["text_3"])),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=12, color=p["text_2"]),
                    itemsizing="constant", bgcolor="rgba(0,0,0,0)"),
        bargap=0.32,
        hovermode="closest",
    )
    layout.update(overrides)
    return layout


PLOTLY_CONFIG = {"displayModeBar": False, "responsive": True}
