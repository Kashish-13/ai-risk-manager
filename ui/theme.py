"""Design system: semantic tokens, global CSS, and the Plotly chart style.

Visual direction: a premium fintech product. A deep-navy sidebar and gradient page headers frame a
soft blue-grey canvas; content sits on white, softly shadowed surfaces. Electric blue marks
interaction, teal marks positive model signals, and risk colours mark risk only — always paired
with a text label. Text/background pairs meet WCAG AA (≥ 4.5:1).

A dark palette is kept only so the page stays legible if a viewer forces Streamlit's built-in dark
mode from its menu.

Streamlit hooks: `st.container(key=...)` renders the documented `st-key-<key>` class; the CSS
below targets those classes and a small set of stable `data-testid` attributes.
"""
from __future__ import annotations

import streamlit as st

PALETTES = {
    "light": {
        # surfaces
        "bg": "#f3f6fb", "surface": "#ffffff", "surface_2": "#f6f8fc", "panel": "#ffffff", "muted_bg": "#eef2f8",
        "border": "#e3e8f0", "border_strong": "#cfd7e3", "grid": "#edf1f6",
        # text
        "text": "#0b1736", "text_2": "#3f4b63", "text_3": "#5b6780",
        # brand
        "accent": "#1f5eff", "accent_soft": "#e8efff", "accent_ink": "#1846c7", "focus": "rgba(31,94,255,.25)",
        "teal": "#0b9e98", "teal_soft": "#e0f5f3", "teal_ink": "#06736f",
        "navy": "#0b1736", "navy_2": "#132a63",
        "shadow": "0 1px 2px rgba(11,23,54,.05)",
        "shadow_card": "0 1px 2px rgba(11,23,54,.04), 0 10px 30px -12px rgba(11,23,54,.14)",
        "shadow_lg": "0 18px 48px -12px rgba(11,23,54,.28), 0 2px 6px rgba(11,23,54,.06)",
        # navigation chrome (deep navy)
        "nav_bg": "#0b1736", "nav_text": "#c9d4ea", "nav_icon": "#8ea0c4", "nav_hover": "rgba(255,255,255,.07)", "nav_active": "#1f5eff",
        # risk: solid (marks), ink (text on tint), bg (tint)
        "risk": {"LOW": "#1a7f4b", "MEDIUM": "#c48a1c", "HIGH": "#d4631c", "CRITICAL": "#c9344b"},
        "risk_ink": {"LOW": "#146c3f", "MEDIUM": "#7d5200", "HIGH": "#a0430b", "CRITICAL": "#a8233a"},
        "risk_bg": {"LOW": "#e6f5ec", "MEDIUM": "#fcf1d6", "HIGH": "#fdebde", "CRITICAL": "#fce8eb"},
        "contrib_pos": "#c9344b", "contrib_neg": "#0b9e98",
        "seq": ["#eef3ff", "#c6d6ff", "#8eaeff", "#4f80ff", "#1846c7"],
        "series": ["#1f5eff", "#0b9e98", "#c48a1c", "#1a7f4b", "#c9344b", "#8792a2"],
    },
    "dark": {
        "bg": "#0f1219", "surface": "#151922", "surface_2": "#131720", "panel": "#151922", "muted_bg": "#1b202b",
        "border": "#262c38", "border_strong": "#353c4a", "grid": "#1d222c",
        "text": "#e6e8ee", "text_2": "#a8afbd", "text_3": "#8a93a3",
        "accent": "#6b9bf5", "accent_soft": "#18264a", "accent_ink": "#a9c4fa", "focus": "rgba(107,155,245,.35)",
        "teal": "#3cc4d9", "teal_soft": "#123036", "teal_ink": "#8fe3ef",
        "navy": "#0b1736", "navy_2": "#132a63",
        "shadow": "0 1px 2px rgba(0,0,0,.35)", "shadow_card": "0 1px 2px rgba(0,0,0,.35)",
        "shadow_lg": "0 16px 40px rgba(0,0,0,.5), 0 2px 8px rgba(0,0,0,.35)",
        "nav_bg": "#0b0e14", "nav_text": "#c3c8d4", "nav_icon": "#7d8597", "nav_hover": "#161a23", "nav_active": "#2f5bb0",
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


HEADING = "'Plus Jakarta Sans', Inter, -apple-system, 'Segoe UI', sans-serif"


def inject_css() -> None:
    p = palette()
    css = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@600;700;800&family=JetBrains+Mono:wght@400;500&display=swap');
:root {{ {_tokens(p)} --heading:{HEADING}; }}

/* ---------- Base ---------- */
html, body, .stApp {{ -webkit-font-smoothing:antialiased; }}
.stApp {{ background:
    radial-gradient(1200px 420px at 85% -120px, rgba(31,94,255,.07), transparent 70%),
    radial-gradient(900px 380px at 10% -160px, rgba(11,158,152,.06), transparent 70%), var(--bg);
  color:var(--text); }}
[data-testid="stAppDeployButton"], [data-testid="stStatusWidget"], [data-testid="stDecoration"] {{ display:none; }}
header[data-testid="stHeader"] {{ background:transparent; height:2.6rem; }}
[data-testid="stMainBlockContainer"] {{ max-width:1480px; padding:.4rem 2.6rem 4.5rem; }}
[data-testid="stMain"] [data-testid="stVerticalBlock"] {{ gap:1.05rem; }}
h1, h2, h3, h4 {{ font-family:var(--heading); letter-spacing:-0.02em; color:var(--text); }}
.mono, code {{ font-family:'JetBrains Mono', ui-monospace, monospace !important; font-size:.92em; }}
.num {{ font-variant-numeric:tabular-nums; }}
a {{ color:var(--accent-ink); }}
*:focus-visible {{ outline:2px solid var(--accent) !important; outline-offset:2px; box-shadow:0 0 0 4px var(--focus) !important; }}
.material-symbols-rounded, .airm-icon {{ font-family:'Material Symbols Rounded'; font-weight:normal; font-style:normal; line-height:1;
  letter-spacing:normal; text-transform:none; white-space:nowrap; -webkit-font-feature-settings:'liga'; }}
[data-testid="stMain"] .stMarkdown p, [data-testid="stMain"] .stMarkdown li {{ font-size:15.5px; line-height:1.6; }}

/* ---------- Sidebar (deep navy) ---------- */
[data-testid="stSidebar"] {{ background:linear-gradient(180deg, #0b1736 0%, #0e1d45 60%, #0b1736 100%); border-right:0; }}
[data-testid="stSidebarUserContent"] {{ padding:.4rem .8rem 1rem; }}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{ gap:.25rem; }}
[data-testid="stSidebar"] [data-testid="stPageLink"] {{ margin:0; }}
[data-testid="stSidebar"] .stMarkdown div {{ margin-bottom:0 !important; }}  /* Streamlit pulls markdown blocks up by -1rem */
[data-testid="stSidebar"] [class*="st-key-navlink-alerts"] a {{ padding-right:48px; position:relative; }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] {{ padding:8px 12px; border-radius:12px; margin:0; min-height:44px; transition:background .12s; }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"]:hover {{ background:var(--nav-hover); }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] p {{ color:var(--nav-text); font-size:15px; font-weight:500; }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] span[data-testid="stIconMaterial"] {{ color:var(--nav-icon); font-size:21px; }}
.airm-brand {{ display:flex; align-items:center; gap:12px; padding:6px 6px 18px; }}
.airm-brand-mark {{ width:38px; height:38px; border-radius:11px; background:linear-gradient(135deg, #3d7bff 0%, #1f5eff 45%, #0bb5ad 100%);
  position:relative; flex:none; box-shadow:0 6px 18px -4px rgba(31,94,255,.6); }}
.airm-brand-mark:before {{ content:""; position:absolute; inset:11px; border:2.5px solid #fff; border-radius:4px; transform:rotate(45deg); }}
.airm-brand-name {{ color:#fff; font-family:var(--heading); font-weight:800; font-size:17px; line-height:1.15; letter-spacing:-.01em; }}
.airm-brand-sub {{ color:#9fb0d2; font-size:12.5px; margin-top:2px; }}
.airm-nav-label {{ color:#7f91b8; font-size:11.5px; font-weight:700; letter-spacing:.12em; text-transform:uppercase; padding:14px 12px 8px; }}
.airm-nav-active {{ display:flex; align-items:center; gap:12px; padding:8px 12px; border-radius:12px; min-height:44px;
  background:linear-gradient(90deg, #1f5eff 0%, #3a74ff 100%); color:#fff; font-size:15px; font-weight:600;
  box-shadow:0 8px 22px -8px rgba(31,94,255,.75), inset 0 1px 0 rgba(255,255,255,.18); }}
.airm-nav-active .airm-icon {{ font-size:21px; color:#fff; }}
.airm-nav-text {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; }}
.airm-user {{ display:flex; gap:12px; align-items:center; padding:16px 10px 10px; border-top:1px solid rgba(255,255,255,.09); margin-top:22px; }}
.airm-avatar {{ width:36px; height:36px; border-radius:50%; background:linear-gradient(135deg, #3d7bff, #0bb5ad); color:#fff; display:grid;
  place-items:center; font-size:13px; font-weight:700; flex:none; }}
.airm-user-name {{ color:#fff; font-size:14px; font-weight:600; line-height:1.25; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.airm-user-email {{ color:#9fb0d2; font-size:12.5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:170px; }}
[data-testid="stSidebar"] .stButton button {{ background:transparent; min-height:36px; font-size:14px; box-shadow:none; }}
[data-testid="stSidebar"] .stButton button p {{ color:#c9d4ea; }}
[data-testid="stSidebar"] .stButton button:hover {{ background:rgba(255,255,255,.07); }}
[data-testid="stSidebarCollapseButton"] span, [data-testid="stSidebarHeader"] span {{ color:#c9d4ea; }}
/* the top-bar popover is rendered next to the main canvas, so it uses the light avatar */
[data-testid="stMain"] .airm-avatar {{ background:var(--accent-soft); color:var(--accent-ink); }}

/* ---------- Top bar ---------- */
div[class*="st-key-topbar"] {{ padding:2px 0 6px; margin-bottom:0; }}
div[class*="st-key-topbar"] [data-testid="stTextInput"] input {{ height:40px; font-size:14.5px; }}
div[class*="st-key-topbar"] [data-testid="stTextInput"] > div {{ background:var(--surface); border-radius:12px; box-shadow:var(--shadow); }}
div[class*="st-key-topbar"] [data-testid="InputInstructions"] {{ display:none; }}
.airm-crumbs {{ color:var(--text-3); font-size:14.5px; display:flex; align-items:center; gap:8px; }}
.airm-crumbs b {{ color:var(--text); font-weight:600; }}
.airm-crumbs .sep {{ color:var(--border-strong); }}

/* ---------- Page header band (navy → electric blue) ---------- */
div[class*="st-key-pagehead"] {{ position:relative; overflow:hidden; border-radius:24px; padding:30px 34px 24px; gap:.9rem;
  background:
    radial-gradient(520px 260px at 100% 0%, rgba(11,181,173,.35), transparent 70%),
    radial-gradient(600px 300px at 70% 120%, rgba(61,123,255,.45), transparent 70%),
    linear-gradient(120deg, #0b1736 0%, #102a6b 55%, #1846c7 100%);
  box-shadow:0 24px 48px -24px rgba(11,23,54,.55); margin:6px 0 6px; }}
div[class*="st-key-pagehead"]:after {{ content:""; position:absolute; inset:0; pointer-events:none; opacity:.35;
  background-image:linear-gradient(rgba(255,255,255,.06) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,.06) 1px, transparent 1px);
  background-size:36px 36px; mask-image:linear-gradient(90deg, transparent 0%, #000 60%); -webkit-mask-image:linear-gradient(90deg, transparent 0%, #000 60%); }}
div[class*="st-key-pagehead"] > div {{ position:relative; z-index:1; }}
.airm-page-head {{ display:flex; align-items:flex-start; gap:18px; }}
.airm-page-icon {{ flex:none; width:56px; height:56px; border-radius:16px; display:grid; place-items:center; font-size:30px; color:#fff;
  background:linear-gradient(135deg, rgba(255,255,255,.22), rgba(255,255,255,.06)); border:1px solid rgba(255,255,255,.22);
  box-shadow:inset 0 1px 0 rgba(255,255,255,.2); }}
.airm-page-head .eyebrow {{ font-size:13px; font-weight:700; color:#8fe3dc; letter-spacing:.1em; text-transform:uppercase; margin-bottom:6px; }}
.airm-page-head h1 {{ font-family:var(--heading); font-size:36px; font-weight:800; margin:0; padding:0; color:#fff; line-height:1.12; letter-spacing:-.028em; }}
.airm-page-head p {{ color:#c8d5f0; margin:8px 0 0; font-size:16.5px; max-width:780px; line-height:1.5; }}
div[class*="st-key-pagehead"] [data-testid="stBaseButton-secondary"], div[class*="st-key-pagehead"] [data-testid="stPopover"] button {{
  background:rgba(255,255,255,.1); color:#fff; border:1px solid rgba(255,255,255,.28); box-shadow:none; }}
div[class*="st-key-pagehead"] [data-testid="stBaseButton-secondary"]:hover {{ background:rgba(255,255,255,.18); border-color:rgba(255,255,255,.5); color:#fff; }}
div[class*="st-key-pagehead"] [data-testid="stBaseButton-secondary"] p, div[class*="st-key-pagehead"] [data-testid="stPopover"] button p {{ color:#fff; }}
div[class*="st-key-pagehead"] [data-testid="stBaseButton-primary"] {{ background:#fff; color:var(--navy); border-color:#fff;
  box-shadow:0 10px 24px -10px rgba(0,0,0,.5); }}
div[class*="st-key-pagehead"] [data-testid="stBaseButton-primary"] p {{ color:var(--navy); font-weight:700; }}
div[class*="st-key-pagehead"] [data-testid="stBaseButton-primary"]:hover {{ background:#eef3ff; }}
div[class*="st-key-pagehead"] .stButton button, div[class*="st-key-pagehead"] .stDownloadButton button {{ min-height:44px; border-radius:12px; }}
.airm-divider {{ height:1px; background:var(--border); margin:0; }}

/* ---------- Workflow steps (inside the page header band) ---------- */
.airm-flow {{ display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin:18px 0 0; }}
.airm-flow-step {{ display:inline-flex; align-items:center; gap:7px; font-size:13.5px; font-weight:500; color:#b4c3e3;
  padding:5px 13px 5px 10px; border-radius:999px; border:1px solid rgba(255,255,255,.16); background:rgba(255,255,255,.05); white-space:nowrap; }}
.airm-flow-step .airm-icon {{ font-size:17px; }}
.airm-flow-step.on {{ color:#062a2a; background:#7fe0d8; border-color:transparent; font-weight:650; }}
.airm-flow-arrow {{ color:rgba(255,255,255,.35); font-size:13px; }}

/* ---------- Surfaces: cards (elevated) and panels ---------- */
[data-testid="stMain"] .stMarkdown:has(.airm-page-head, .airm-card-title, .airm-section, .airm-kpi-label, .airm-flow, .airm-explain-grid,
  .airm-demo-meta, .airm-result, .airm-hero, .airm-hv, .airm-tile, .airm-wf, .airm-meter, .airm-strip) div {{ margin-bottom:0 !important; }}
div[class*="st-key-card-"], div[class*="st-key-panel-"] {{ background:var(--surface); border:1px solid rgba(223,229,238,.85); border-radius:20px;
  padding:24px 26px; gap:.8rem; box-shadow:var(--shadow-card); }}
div[class*="st-key-card-"] div[class*="st-key-card-"], div[class*="st-key-panel-"] div[class*="st-key-card-"] {{
  box-shadow:none; border:0; border-top:1px solid var(--border); border-radius:0; padding:18px 0 0; background:transparent; }}
.airm-card-title {{ font-family:var(--heading); font-size:19px; font-weight:750; color:var(--text); margin:0; letter-spacing:-.015em; }}
.airm-card-sub {{ font-size:14.5px; color:var(--text-3); margin:4px 0 6px; line-height:1.45; }}
.airm-section {{ display:flex; align-items:center; gap:12px; margin:22px 0 2px; flex-wrap:wrap; }}
.airm-section h3 {{ font-family:var(--heading); font-size:23px; font-weight:800; margin:0; padding:0; color:var(--text); letter-spacing:-.022em; }}
.airm-scope {{ display:inline-flex; align-items:center; gap:7px; font-size:13px; font-weight:600; color:var(--text-2);
  background:var(--muted-bg); border-radius:999px; padding:3px 12px; }}
.airm-scope.model {{ color:var(--accent-ink); background:var(--accent-soft); }}
.airm-scope i {{ width:7px; height:7px; border-radius:50%; background:currentColor; display:inline-block; opacity:.8; }}

/* ---------- Metric strips: one elevated band with dividers ---------- */
.airm-strip, .airm-explain-grid {{ display:grid; grid-template-columns:repeat(var(--cols), minmax(0,1fr)); background:var(--surface);
  border:1px solid rgba(223,229,238,.85); border-radius:20px; box-shadow:var(--shadow-card); margin:2px 0 6px; overflow:hidden; }}
.airm-metric, .airm-explain {{ padding:20px 24px; border-left:1px solid var(--border); min-width:0; position:relative; }}
.airm-metric:first-child, .airm-explain:first-child {{ border-left:0; }}
.airm-metric-label, .airm-kpi-label, .airm-explain .label {{ font-size:14px; color:var(--text-2); font-weight:600; white-space:nowrap; overflow:hidden;
  text-overflow:ellipsis; display:flex; align-items:center; gap:8px; }}
.airm-kpi-label span {{ min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.airm-kpi-label i {{ width:9px; height:9px; border-radius:3px; display:inline-block; flex:none; }}
.airm-metric-value, .airm-kpi-value, .airm-explain .value {{ font-family:var(--heading); font-size:30px; font-weight:800; color:var(--text); margin-top:6px;
  letter-spacing:-.03em; font-variant-numeric:tabular-nums; line-height:1.15; }}
.airm-metric-value small {{ font-size:14px; color:var(--text-3); font-weight:500; margin-left:4px; }}
.airm-metric-note, .airm-kpi-note {{ font-size:13.5px; color:var(--text-3); margin-top:4px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.airm-explain p {{ font-size:14px; color:var(--text-3); margin:6px 0 0; line-height:1.5; }}
div[class*="st-key-kpistrip-"] {{ background:var(--surface); border:1px solid rgba(223,229,238,.85); border-radius:20px; box-shadow:var(--shadow-card);
  gap:0; margin:2px 0 6px; overflow:hidden; }}
div[class*="st-key-kpistrip-"] [data-testid="stHorizontalBlock"] {{ gap:0; }}
div[class*="st-key-kpistrip-"] [data-testid="stColumn"] {{ border-left:1px solid var(--border); padding:18px 22px 14px; min-width:0; }}
div[class*="st-key-kpistrip-"] [data-testid="stColumn"]:first-child {{ border-left:0; }}
div[class*="st-key-kpistrip-"] [data-testid="stVerticalBlock"] {{ gap:0; }}
div[class*="st-key-kpistrip-"] .stMarkdown div {{ margin-bottom:0 !important; }}
div[class*="st-key-kpistrip-"] .stButton {{ margin-top:8px; }}
div[class*="st-key-kpistrip-"] .stButton button {{ padding:0; min-height:22px; font-size:14px; color:var(--accent-ink); font-weight:600; }}
div[class*="st-key-kpistrip-"] .stButton button:hover {{ text-decoration:underline; }}
@media (max-width: 1100px) {{
  .airm-strip, .airm-explain-grid {{ grid-template-columns:repeat(min(var(--cols),3), minmax(0,1fr)); }}
  .airm-metric:nth-child(4), .airm-explain:nth-child(4) {{ border-left:0; }}
  .airm-metric:nth-child(n+4), .airm-explain:nth-child(n+4) {{ border-top:1px solid var(--border); }}
}}

/* ---------- Dashboard hero ---------- */
div[class*="st-key-hero"] {{ position:relative; overflow:hidden; border-radius:28px; padding:44px 44px 40px; margin:6px 0 4px;
  background:
    radial-gradient(640px 360px at 92% 8%, rgba(11,181,173,.38), transparent 70%),
    radial-gradient(720px 420px at 62% 125%, rgba(61,123,255,.55), transparent 70%),
    linear-gradient(118deg, #081230 0%, #0e2462 52%, #1846c7 100%);
  box-shadow:0 30px 60px -30px rgba(11,23,54,.7); }}
div[class*="st-key-hero"]:after {{ content:""; position:absolute; inset:0; pointer-events:none; opacity:.4;
  background-image:linear-gradient(rgba(255,255,255,.06) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,.06) 1px, transparent 1px);
  background-size:40px 40px; mask-image:radial-gradient(ellipse at 75% 40%, #000 0%, transparent 70%);
  -webkit-mask-image:radial-gradient(ellipse at 75% 40%, #000 0%, transparent 70%); }}
div[class*="st-key-hero"] > div {{ position:relative; z-index:1; }}
.airm-hero .chip {{ display:inline-flex; align-items:center; gap:8px; font-size:13.5px; font-weight:600; color:#bff3ee;
  background:rgba(11,181,173,.16); border:1px solid rgba(127,224,216,.35); border-radius:999px; padding:6px 14px 6px 10px; }}
.airm-hero .chip i {{ width:8px; height:8px; border-radius:50%; background:#5fe0d6; box-shadow:0 0 0 4px rgba(95,224,214,.18); display:inline-block; }}
.airm-hero h1 {{ font-family:var(--heading); font-size:58px; line-height:1.03; font-weight:800; color:#fff; letter-spacing:-.04em; margin:22px 0 0; padding:0; }}
.airm-hero h1 em {{ font-style:normal; background:linear-gradient(90deg, #7fb0ff 0%, #6fe7dc 100%); -webkit-background-clip:text; background-clip:text;
  color:transparent; }}
.airm-hero p {{ color:#cad7f2; font-size:18.5px; line-height:1.55; max-width:560px; margin:18px 0 0; }}
.airm-hero-trust {{ display:flex; flex-wrap:wrap; gap:10px 22px; margin-top:6px; color:#a9bbe0; font-size:14px; }}
.airm-hero-trust span {{ display:inline-flex; align-items:center; gap:7px; }}
.airm-hero-trust .airm-icon {{ font-size:18px; color:#6fe7dc; }}
.airm-hero-trust b {{ color:#fff; font-weight:600; }}
div[class*="st-key-hero"] .stButton button {{ min-height:52px; border-radius:14px; padding:0 16px; }}
div[class*="st-key-hero"] .stButton button p {{ font-size:16px; font-weight:700; white-space:nowrap; }}
div[class*="st-key-hero"] [data-testid="stBaseButton-primary"] {{ background:linear-gradient(90deg, #ffffff, #e9f0ff); color:var(--navy); border:0;
  box-shadow:0 14px 30px -12px rgba(0,0,0,.6); }}
div[class*="st-key-hero"] [data-testid="stBaseButton-primary"] p {{ color:var(--navy); }}
div[class*="st-key-hero"] [data-testid="stBaseButton-secondary"] {{ background:rgba(255,255,255,.08); border:1px solid rgba(255,255,255,.3); box-shadow:none; }}
div[class*="st-key-hero"] [data-testid="stBaseButton-secondary"] p {{ color:#fff; }}
div[class*="st-key-hero"] [data-testid="stBaseButton-secondary"]:hover {{ background:rgba(255,255,255,.16); }}

/* hero visual: a product preview built from real workspace and model values */
.airm-hv {{ position:relative; min-height:390px; }}
.airm-hv .glass {{ position:absolute; background:linear-gradient(160deg, rgba(255,255,255,.16), rgba(255,255,255,.05)); border:1px solid rgba(255,255,255,.2);
  border-radius:22px; box-shadow:0 30px 60px -20px rgba(0,0,0,.55), inset 0 1px 0 rgba(255,255,255,.18); backdrop-filter:blur(14px);
  -webkit-backdrop-filter:blur(14px); color:#fff; }}
.airm-hv .main {{ left:6%; right:0; top:10px; padding:22px 24px 24px; }}
.airm-hv .hv-head {{ display:flex; align-items:center; justify-content:space-between; font-size:13.5px; color:#b8c7e8; font-weight:600; }}
.airm-hv .hv-head b {{ color:#fff; font-family:var(--heading); font-size:16px; font-weight:750; }}
.airm-hv .live {{ display:inline-flex; align-items:center; gap:7px; font-size:12.5px; color:#bff3ee; background:rgba(11,181,173,.18);
  border-radius:999px; padding:3px 10px; }}
.airm-hv .live i {{ width:7px; height:7px; border-radius:50%; background:#5fe0d6; display:inline-block; }}
.airm-hv .hv-body {{ display:grid; grid-template-columns:156px 1fr; gap:26px; align-items:center; margin-top:18px; }}
.airm-hv .ring {{ width:156px; height:156px; border-radius:50%; display:grid; place-items:center;
  background:conic-gradient(#5fe0d6 0 var(--pct), rgba(255,255,255,.12) var(--pct) 100%); }}
.airm-hv .ring > div {{ width:132px; height:132px; border-radius:50%; background:#0f2a6a; display:grid; place-items:center; text-align:center;
  box-shadow:inset 0 2px 10px rgba(0,0,0,.35); padding:0 14px; }}
.airm-hv .ring b {{ display:block; font-family:var(--heading); font-size:30px; font-weight:800; letter-spacing:-.03em; line-height:1; }}
.airm-hv .ring span {{ display:block; font-size:12px; color:#b8c7e8; margin-top:6px; line-height:1.3; }}
.airm-hv .bars {{ display:flex; flex-direction:column; gap:11px; }}
.airm-hv .bar {{ display:grid; grid-template-columns:66px 1fr 44px; align-items:center; gap:10px; font-size:13px; color:#cad7f2; }}
.airm-hv .bar .track {{ height:9px; border-radius:999px; background:rgba(255,255,255,.1); overflow:hidden; }}
.airm-hv .bar .fill {{ height:100%; border-radius:999px; }}
.airm-hv .bar b {{ text-align:right; color:#fff; font-weight:600; font-variant-numeric:tabular-nums; }}
.airm-hv .bars-title {{ font-size:12.5px; color:#9fb0d2; font-weight:600; letter-spacing:.06em; text-transform:uppercase; margin-bottom:2px; }}
.airm-hv .float-a {{ left:-2%; bottom:6px; padding:14px 18px; display:flex; gap:12px; align-items:center;
  background:linear-gradient(160deg, rgba(255,255,255,.95), rgba(240,245,255,.92)); color:var(--navy); }}
.airm-hv .float-a .ico {{ width:42px; height:42px; border-radius:12px; display:grid; place-items:center; background:#fce8eb; color:#c9344b; font-size:24px; }}
.airm-hv .float-a b {{ display:block; font-family:var(--heading); font-size:20px; font-weight:800; line-height:1.1; }}
.airm-hv .float-a span {{ font-size:13px; color:#5b6780; }}
.airm-hv .float-b {{ right:-8px; bottom:0; padding:14px 18px; width:44%; min-width:210px; }}
.airm-hv .float-b .t {{ font-size:12.5px; color:#9fb0d2; font-weight:600; letter-spacing:.06em; text-transform:uppercase; }}
.airm-hv .drv {{ display:grid; grid-template-columns:44px 1fr; gap:10px; align-items:center; font-size:13px; margin-top:9px; }}
.airm-hv .drv .track {{ height:7px; border-radius:999px; background:rgba(255,255,255,.12); }}
.airm-hv .drv .fill {{ height:100%; border-radius:999px; background:linear-gradient(90deg, #ff8095, #ffb36b); }}

/* ---------- Dashboard key-metric tiles: four distinct tiles ---------- */
div[class*="st-key-stats-"] [data-testid="stHorizontalBlock"] {{ gap:18px; }}
div[class*="st-key-stats-"] [data-testid="stColumn"] {{ position:relative; overflow:hidden; border-radius:22px; padding:22px 24px 16px; min-width:0;
  background:var(--surface); border:1px solid rgba(223,229,238,.85); box-shadow:var(--shadow-card); }}
div[class*="st-key-stats-"] [data-testid="stColumn"] [data-testid="stVerticalBlock"] {{ gap:0; }}
div[class*="st-key-stats-"] [data-testid="stColumn"]:before {{ content:""; position:absolute; width:180px; height:180px; right:-60px; top:-70px;
  border-radius:50%; background:radial-gradient(circle, var(--tile-glow, rgba(31,94,255,.14)), transparent 70%); }}
div[class*="st-key-stats-"] [data-testid="stColumn"]:nth-child(1) {{ background:linear-gradient(135deg, #0b1736 0%, #143180 70%, #1f5eff 130%); border:0; }}
div[class*="st-key-stats-"] [data-testid="stColumn"]:nth-child(1) {{ --tile-glow:rgba(111,231,220,.35); }}
div[class*="st-key-stats-"] [data-testid="stColumn"]:nth-child(2) {{ --tile-glow:rgba(201,52,75,.16); }}
div[class*="st-key-stats-"] [data-testid="stColumn"]:nth-child(3) {{ --tile-glow:rgba(11,158,152,.18); }}
div[class*="st-key-stats-"] [data-testid="stColumn"]:nth-child(4) {{ --tile-glow:rgba(196,138,28,.2); }}
.airm-tile {{ position:relative; }}
.airm-tile .ico {{ width:46px; height:46px; border-radius:14px; display:grid; place-items:center; font-size:25px; margin-bottom:16px; }}
.airm-tile .label {{ font-size:15px; font-weight:600; color:var(--text-2); }}
.airm-tile .value {{ font-family:var(--heading); font-size:40px; font-weight:800; letter-spacing:-.035em; line-height:1.08; color:var(--text);
  margin-top:4px; font-variant-numeric:tabular-nums; }}
.airm-tile .note {{ font-size:14px; color:var(--text-3); margin-top:6px; line-height:1.4; min-height:2.8em; }}
.airm-tile.dark .label {{ color:#c8d5f0; }} .airm-tile.dark .value {{ color:#fff; }} .airm-tile.dark .note {{ color:#a9bbe0; }}
div[class*="st-key-stats-"] .stButton {{ margin-top:12px; }}
div[class*="st-key-stats-"] .stButton button {{ padding:0; min-height:24px; font-size:14.5px; color:var(--accent-ink); font-weight:650; }}
div[class*="st-key-stats-"] .stButton button p {{ font-size:14.5px; font-weight:650; }}
div[class*="st-key-stats-"] [data-testid="stColumn"]:nth-child(1) .stButton button p,
div[class*="st-key-stats-"] [data-testid="stColumn"]:nth-child(1) .stButton button span {{ color:#7fe0d8; }}

/* ---------- Dashboard workflow steps ---------- */
.airm-wf {{ display:grid; grid-template-columns:repeat(5, minmax(0,1fr)); gap:16px; position:relative; margin-top:4px; }}
.airm-wf:before {{ content:""; position:absolute; left:8%; right:8%; top:38px; height:2px;
  background:linear-gradient(90deg, #1f5eff, #0b9e98); opacity:.35; }}
.airm-wf-step {{ position:relative; background:var(--surface); border:1px solid rgba(223,229,238,.85); border-radius:20px; padding:22px 20px 20px;
  box-shadow:var(--shadow-card); text-align:left; }}
.airm-wf-step .ico {{ width:44px; height:44px; border-radius:14px; display:grid; place-items:center; font-size:24px; color:#fff;
  background:linear-gradient(135deg, #1f5eff, #0b9e98); box-shadow:0 10px 20px -10px rgba(31,94,255,.8); }}
.airm-wf-step .n {{ position:absolute; top:20px; right:20px; font-family:var(--heading); font-size:13px; font-weight:800; color:var(--text-3); }}
.airm-wf-step h4 {{ font-family:var(--heading); font-size:17.5px; font-weight:750; margin:16px 0 0; padding:0; color:var(--text); }}
.airm-wf-step .fig {{ font-family:var(--heading); font-size:26px; font-weight:800; color:var(--accent-ink); margin-top:8px; letter-spacing:-.02em; }}
.airm-wf-step p {{ font-size:14px; color:var(--text-3); margin:4px 0 0; line-height:1.45; }}
@media (max-width: 1100px) {{ .airm-wf {{ grid-template-columns:repeat(2, minmax(0,1fr)); }} .airm-wf:before {{ display:none; }} }}

/* ---------- Meters (model performance) ---------- */
.airm-meter {{ padding:12px 0 14px; border-bottom:1px solid var(--border); }}
.airm-meter:last-child {{ border-bottom:0; }}
.airm-meter .top {{ display:flex; justify-content:space-between; align-items:baseline; gap:10px; }}
.airm-meter .top span {{ font-size:15px; font-weight:600; color:var(--text-2); }}
.airm-meter .top b {{ font-family:var(--heading); font-size:24px; font-weight:800; color:var(--text); letter-spacing:-.02em; }}
.airm-meter .track {{ height:9px; border-radius:999px; background:var(--muted-bg); overflow:hidden; margin-top:8px; }}
.airm-meter .fill {{ height:100%; border-radius:999px; background:linear-gradient(90deg, #1f5eff, #0b9e98); }}
.airm-meter small {{ display:block; font-size:13.5px; color:var(--text-3); margin-top:6px; }}

/* ---------- Demo scenarios ---------- */
div[class*="st-key-demo-"] .stButton button {{ height:auto; min-height:0; padding:13px 15px; justify-content:flex-start; text-align:left;
  white-space:normal; line-height:1.35; border-radius:14px; background:var(--surface-2); border-color:var(--border); }}
div[class*="st-key-demo-"] .stButton button:hover {{ border-color:var(--accent); background:var(--accent-soft); }}
div[class*="st-key-demo-"] .stButton button p {{ font-size:15px; font-weight:650; }}
.airm-demo-meta {{ font-size:13.5px; color:var(--text-3); margin:6px 2px 0; line-height:1.45; }}
.airm-demo-meta b {{ font-weight:650; color:var(--text-2); }}

/* ---------- Risk result header ---------- */
.airm-result {{ display:flex; align-items:flex-end; gap:24px; flex-wrap:wrap; margin:4px 0 2px; }}
.airm-result .score {{ font-family:var(--heading); font-size:60px; font-weight:800; letter-spacing:-.04em; line-height:1; font-variant-numeric:tabular-nums; }}
.airm-result .score small {{ font-size:18px; color:var(--text-3); font-weight:600; margin-left:4px; letter-spacing:0; }}
.airm-result .facts {{ display:flex; flex-direction:column; gap:6px; font-size:15px; color:var(--text-2); }}
.airm-result .facts b {{ color:var(--text); font-weight:650; }}
.airm-why {{ margin:6px 0 0; padding:0; list-style:none; }}
.airm-why li {{ display:flex; gap:12px; align-items:baseline; padding:10px 0; border-bottom:1px solid var(--border); font-size:15px; color:var(--text-2); }}
.airm-why li:last-child {{ border-bottom:0; }}
.airm-why li b {{ color:var(--text); font-weight:650; }}
.airm-why .dir {{ flex:none; width:10px; height:10px; border-radius:50%; margin-top:5px; }}

/* ---------- Badges ---------- */
.airm-badge {{ display:inline-flex; align-items:center; gap:7px; padding:3px 11px; border-radius:999px; font-size:13px;
  font-weight:650; line-height:1.55; white-space:nowrap; letter-spacing:.01em; }}
.airm-badge i {{ width:7px; height:7px; border-radius:50%; display:inline-block; }}
.airm-badge.neutral {{ background:var(--muted-bg); color:var(--text-2); }}

/* ---------- Key–value grids, recommendation, notes ---------- */
.airm-kv {{ display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:0; margin-top:4px; }}
.airm-kv > div {{ padding:12px 2px; border-bottom:1px solid var(--border); }}
.airm-kv > div:nth-child(odd) {{ padding-right:16px; }}
.airm-kv span {{ display:block; font-size:13.5px; color:var(--text-3); }}
.airm-kv b {{ display:block; font-size:16px; color:var(--text); font-weight:650; margin-top:2px; font-variant-numeric:tabular-nums; }}
.airm-reco {{ border-radius:16px; padding:16px 18px; margin:10px 0 2px; }}
.airm-reco-label {{ font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:.08em; }}
.airm-reco-title {{ font-family:var(--heading); font-size:18px; font-weight:750; margin-top:4px; color:var(--text); }}
.airm-reco p {{ margin:4px 0 0; font-size:15px; color:var(--text-2); }}
.airm-note {{ position:relative; font-size:14.5px; color:var(--text-2); background:rgba(31,94,255,.05); border:1px solid rgba(31,94,255,.12);
  border-radius:14px; padding:13px 16px 13px 46px; margin:16px 0 4px; line-height:1.55; }}
.airm-note:before {{ content:"info"; position:absolute; left:16px; top:12px; font-family:'Material Symbols Rounded'; font-size:21px; color:var(--accent);
  line-height:1.2; }}
.airm-note b {{ color:var(--text); font-weight:650; }}

/* ---------- Empty states ---------- */
.airm-empty {{ text-align:center; padding:30px 20px 20px; }}
.airm-empty-icon {{ font-family:'Material Symbols Rounded'; font-size:30px; color:var(--accent); line-height:1; width:58px; height:58px;
  display:inline-grid; place-items:center; border-radius:18px; background:var(--accent-soft); }}
.airm-empty h4 {{ font-family:var(--heading); font-size:19px; font-weight:750; margin:14px 0 6px; padding:0; color:var(--text); }}
.airm-empty p {{ font-size:15px; color:var(--text-2); margin:0 auto; max-width:460px; }}

/* ---------- Timeline, notes ---------- */
.airm-timeline {{ list-style:none; margin:4px 0 0; padding:0; }}
.airm-timeline li {{ position:relative; padding:0 0 16px 24px; font-size:15px; color:var(--text); line-height:1.45; }}
.airm-timeline li:before {{ content:""; position:absolute; left:1px; top:5px; width:11px; height:11px; border-radius:50%; background:var(--surface);
  border:2.5px solid var(--accent); box-sizing:border-box; }}
.airm-timeline li:after {{ content:""; position:absolute; left:6px; top:19px; bottom:2px; width:1.5px; background:var(--border); }}
.airm-timeline li:last-child:after {{ display:none; }}
.airm-timeline span {{ display:block; color:var(--text-3); font-size:13.5px; margin-top:1px; }}
.airm-notebox {{ border-bottom:1px solid var(--border); padding:12px 0; font-size:15px; color:var(--text); white-space:pre-wrap; word-break:break-word; line-height:1.5; }}
.airm-notebox span {{ display:block; color:var(--text-3); font-size:13.5px; margin-bottom:3px; white-space:normal; }}

/* ---------- Lists, meta, progress, comparison table ---------- */
.airm-list {{ margin:0; }}
.airm-row {{ display:flex; align-items:center; gap:12px; padding:12px 2px; border-top:1px solid var(--border); font-size:15px; color:var(--text); min-width:0; }}
.airm-row:first-child {{ border-top:0; }}
.airm-row .grow {{ flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.airm-row .sub {{ color:var(--text-3); font-size:13.5px; white-space:nowrap; }}
.airm-row .id {{ font-family:'JetBrains Mono', ui-monospace, monospace; font-size:14px; font-weight:500; color:var(--text); }}
.airm-meta {{ display:flex; flex-wrap:wrap; gap:6px 18px; font-size:14px; color:var(--text-3); margin:6px 0 2px; }}
.airm-meta b {{ color:var(--text-2); font-weight:600; }}
.airm-bulk {{ display:flex; align-items:center; gap:10px; font-size:14.5px; color:var(--text-2); }}
.airm-bulk b {{ color:var(--text); }}
.airm-progress {{ height:7px; border-radius:999px; background:var(--muted-bg); overflow:hidden; margin-top:8px; }}
.airm-progress > div {{ height:100%; border-radius:999px; background:linear-gradient(90deg, var(--accent), var(--teal)); }}
.airm-delta-up {{ color:var(--risk-low-ink); font-weight:650; }}
.airm-delta-down {{ color:var(--risk-critical-ink); font-weight:650; }}
.airm-status-dot {{ display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:6px; vertical-align:middle; }}
.airm-compare {{ width:100%; border-collapse:collapse; font-size:15px; font-variant-numeric:tabular-nums; }}
.airm-compare th {{ text-align:right; font-weight:600; color:var(--text-3); font-size:13.5px; padding:9px 8px; border-bottom:1px solid var(--border); }}
.airm-compare th:first-child, .airm-compare td:first-child {{ text-align:left; padding-left:0; }}
.airm-compare td {{ text-align:right; padding:10px 8px; border-bottom:1px solid var(--border); color:var(--text); }}
.airm-compare tr:last-child td {{ border-bottom:0; }}
.airm-compare td.muted {{ color:var(--text-3); }}
.airm-caption {{ font-size:13.5px; color:var(--text-3); margin-top:2px; }}
.airm-rule {{ border-top:1px solid var(--border); margin:6px 0; height:0; }}
.stMarkdown:has(.airm-rule) div {{ margin-bottom:0 !important; }}
.airm-legend {{ display:flex; flex-wrap:wrap; gap:6px 16px; font-size:14px; color:var(--text-2); }}
.airm-legend i {{ display:inline-block; width:10px; height:10px; border-radius:3px; margin-right:7px; }}

/* ---------- Widgets ---------- */
.stButton button, .stDownloadButton button, [data-testid="stFormSubmitButton"] button, [data-testid="stPopover"] button {{
  font-weight:600; min-height:42px; box-shadow:var(--shadow); border-radius:12px; }}
.stButton button p, .stDownloadButton button p, [data-testid="stPopover"] button p {{ font-size:15px; }}
button[kind="tertiary"], button[data-testid="stBaseButton-tertiary"] {{ box-shadow:none !important; }}
[data-testid="stMain"] [data-testid="stBaseButton-primary"] {{ background:linear-gradient(90deg, #1f5eff, #3a74ff); border:0;
  box-shadow:0 10px 22px -12px rgba(31,94,255,.9), inset 0 1px 0 rgba(255,255,255,.15); }}
[data-testid="stMain"] [data-testid="stBaseButton-primary"]:hover {{ background:linear-gradient(90deg, #1a52e6, #2f68f5); }}
[data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label {{ font-size:14.5px; font-weight:600; color:var(--text-2); }}
[data-testid="stTabs"] [data-baseweb="tab-list"] {{ gap:26px; border-bottom:1px solid var(--border); }}
[data-testid="stTabs"] [data-baseweb="tab"] {{ padding:10px 0; font-weight:600; }}
[data-testid="stTabs"] [data-baseweb="tab"] p {{ font-size:15px; }}
[data-testid="stExpander"] details {{ border-radius:14px; background:var(--surface-2); border-color:var(--border); }}
[data-testid="stExpander"] summary p {{ font-size:15px; font-weight:600; }}
[data-testid="stFileUploaderDropzone"] {{ background:linear-gradient(180deg, #f7f9ff, #eef3ff); border:1.5px dashed #9db6f5; border-radius:18px; padding:34px; }}
[data-testid="stFileUploaderDropzone"]:hover {{ border-color:var(--accent); }}
[data-testid="stDataFrame"] {{ border-radius:14px; overflow:hidden; }}
[data-testid="stCaptionContainer"] {{ color:var(--text-3); font-size:14px; }}
[data-testid="stMain"] [data-testid="stButtonGroup"] > div {{ background:var(--surface); border-radius:14px; padding:4px; gap:4px;
  box-shadow:var(--shadow-card); border:1px solid rgba(223,229,238,.85); }}
[data-testid="stMain"] button[data-variant="segmented_control"] {{ border:0 !important; border-radius:10px !important; min-height:40px;
  padding:0 18px; box-shadow:none; background:transparent; color:var(--text-2); }}
[data-testid="stMain"] button[data-variant="segmented_control"]:hover {{ background:var(--muted-bg); color:var(--text); }}
[data-testid="stMain"] button[data-variant="segmented_control"] p {{ font-size:15px; font-weight:600; }}
[data-testid="stMain"] button[data-variant="segmented_control"][aria-checked="true"] {{ background:var(--navy) !important; color:#fff !important;
  box-shadow:0 8px 18px -10px rgba(11,23,54,.8); }}
[data-testid="stMain"] button[data-variant="segmented_control"][aria-checked="true"] p {{ color:#fff; }}
[data-testid="stMain"] [data-testid="stButtonGroup"]:not(:has(button[data-variant="segmented_control"])) > div {{
  background:transparent; box-shadow:none; border:0; padding:0; }}
[data-testid="stMain"] [data-testid="stBaseButton-primary"]:disabled {{ background:var(--muted-bg); color:var(--text-3); box-shadow:none; }}
div[role="dialog"] {{ border-radius:20px !important; box-shadow:var(--shadow-lg) !important; }}
[data-testid="stToast"] {{ border-radius:14px; box-shadow:var(--shadow-lg); }}
[data-testid="stAlertContainer"] {{ border-radius:14px; }}
[data-testid="stPopoverBody"] {{ border-radius:16px; box-shadow:var(--shadow-lg); }}
@media (max-width: 1360px) {{
  div[class*="st-key-hero"] [data-testid="stHorizontalBlock"]:has(.airm-hv) {{ flex-wrap:wrap; row-gap:28px; }}
  div[class*="st-key-hero"] [data-testid="stHorizontalBlock"]:has(.airm-hv) > [data-testid="stColumn"] {{ flex:1 1 100% !important; width:100% !important; }}
  .airm-hv {{ max-width:620px; }}
  div[class*="st-key-ovtools"] [data-testid="stHorizontalBlock"] {{ flex-wrap:wrap; row-gap:8px; }}
  div[class*="st-key-ovtools"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-child {{ flex:1 1 100% !important; }}
  div[class*="st-key-ovrow-"] [data-testid="stHorizontalBlock"]:has(div[class*="st-key-card-ov-"]) {{ flex-wrap:wrap; row-gap:18px; }}
  div[class*="st-key-ovrow-"] [data-testid="stHorizontalBlock"]:has(div[class*="st-key-card-ov-"]) > [data-testid="stColumn"] {{
    flex:1 1 100% !important; width:100% !important; }}
  div[class*="st-key-stats-"] [data-testid="stHorizontalBlock"] {{ flex-wrap:wrap; row-gap:18px; }}
  div[class*="st-key-stats-"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{ flex:1 1 calc(50% - 9px) !important; min-width:calc(50% - 9px); }}
}}
@media (max-width: 900px) {{
  [data-testid="stMainBlockContainer"] {{ padding:.4rem 1.1rem 3rem; }}
  div[class*="st-key-hero"] {{ padding:30px 24px; }} .airm-hero h1 {{ font-size:38px; }}
  .airm-page-head h1 {{ font-size:28px; }} .airm-page-icon {{ display:none; }}
}}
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
        font=dict(family="Inter, -apple-system, Segoe UI, sans-serif", size=13.5, color=p["text_3"]),
        hoverlabel=dict(bgcolor=p["surface"], bordercolor=p["border_strong"], font=dict(color=p["text"], size=13.5, family="Inter, sans-serif")),
        xaxis=dict(automargin=True, showgrid=False, zeroline=False, showline=True, linecolor=p["border"], ticks="", tickfont=dict(color=p["text_3"], size=13)),
        yaxis=dict(automargin=True, gridcolor=p["grid"], zeroline=False, showline=False, ticks="", tickfont=dict(color=p["text_3"], size=13)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=13.5, color=p["text_2"]),
                    itemsizing="constant", bgcolor="rgba(0,0,0,0)"),
        bargap=0.32,
        hovermode="closest",
    )
    layout.update(overrides)
    return layout


PLOTLY_CONFIG = {"displayModeBar": False, "responsive": True}
