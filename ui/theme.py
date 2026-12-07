"""Design tokens, global CSS, and the Plotly chart style for light and dark modes.

Risk colours were checked with a colour-vision validator for each mode's
surface; risk levels are always shown with a text label as well.
"""
from __future__ import annotations

import streamlit as st

PALETTES = {
    "light": {
        "bg": "#f6f5f1", "surface": "#ffffff", "surface_2": "#faf9f6", "muted_bg": "#f1efe9",
        "border": "#e6e3dc", "border_strong": "#d6d2c8", "grid": "#eeece6",
        "text": "#15171c", "text_2": "#5b616e", "text_3": "#8a8f99",
        "accent": "#2b59c3", "accent_soft": "#ebf0fb", "accent_ink": "#22479c",
        "shadow": "0 1px 2px rgba(21,23,28,.04), 0 1px 1px rgba(21,23,28,.02)",
        "risk": {"LOW": "#1f9d63", "MEDIUM": "#ddac1e", "HIGH": "#c95d14", "CRITICAL": "#a01c3a"},
        "risk_ink": {"LOW": "#116b40", "MEDIUM": "#7a5a00", "HIGH": "#94400a", "CRITICAL": "#8a1530"},
        "risk_bg": {"LOW": "#e8f5ee", "MEDIUM": "#fbf3dc", "HIGH": "#fbeadf", "CRITICAL": "#f8e4e8"},
        "contrib_pos": "#a01c3a", "contrib_neg": "#2b59c3",
        "seq": ["#eef3fc", "#c9d8f5", "#8eabeb", "#4a77d6", "#22479c"],
    },
    "dark": {
        "bg": "#0f1217", "surface": "#171b22", "surface_2": "#1b2029", "muted_bg": "#1d222b",
        "border": "#262c36", "border_strong": "#343b48", "grid": "#232832",
        "text": "#e8eaee", "text_2": "#a3a9b4", "text_3": "#737a87",
        "accent": "#6f93ec", "accent_soft": "#1c2742", "accent_ink": "#a9c0f5",
        "shadow": "0 1px 2px rgba(0,0,0,.3)",
        "risk": {"LOW": "#2a9f6a", "MEDIUM": "#ba9820", "HIGH": "#c2521c", "CRITICAL": "#e64d8c"},
        "risk_ink": {"LOW": "#6fd3a3", "MEDIUM": "#e3c55c", "HIGH": "#f0956a", "CRITICAL": "#f594bb"},
        "risk_bg": {"LOW": "#12291f", "MEDIUM": "#2b2614", "HIGH": "#2e1c13", "CRITICAL": "#2f1522"},
        "contrib_pos": "#e64d8c", "contrib_neg": "#6f93ec",
        "seq": ["#1c2742", "#24396b", "#33539b", "#5578d0", "#8eabf0"],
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


def inject_css() -> None:
    p = palette()
    css = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
:root {{
  --bg:{p['bg']}; --surface:{p['surface']}; --surface-2:{p['surface_2']}; --muted-bg:{p['muted_bg']};
  --border:{p['border']}; --border-strong:{p['border_strong']};
  --text:{p['text']}; --text-2:{p['text_2']}; --text-3:{p['text_3']};
  --accent:{p['accent']}; --accent-soft:{p['accent_soft']}; --accent-ink:{p['accent_ink']}; --shadow:{p['shadow']};
  --nav-text:#c7d0de; --nav-muted:#7f8ca3; --nav-hover:rgba(255,255,255,.05); --nav-active:rgba(126,162,242,.14);
}}
html, body, .stApp {{ font-feature-settings:"cv11","ss01"; -webkit-font-smoothing:antialiased; }}
.stApp {{ background:var(--bg); }}
[data-testid="stAppDeployButton"], [data-testid="stStatusWidget"] {{ display:none; }}
header[data-testid="stHeader"] {{ background:transparent; }}
[data-testid="stMainBlockContainer"] {{ max-width:1360px; padding:1.1rem 2.4rem 4rem; }}
h1, h2, h3, h4 {{ letter-spacing:-0.015em; }}
.mono, code {{ font-family:'JetBrains Mono', ui-monospace, monospace !important; }}
.num {{ font-variant-numeric:tabular-nums; }}

/* Sidebar */
[data-testid="stSidebar"] {{ border-right:1px solid rgba(255,255,255,.06); }}
[data-testid="stSidebarUserContent"] {{ padding-top:.4rem; }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] {{ padding:3px 10px; border-radius:6px; margin:0; min-height:32px; }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"]:hover {{ background:var(--nav-hover); }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] p {{ color:var(--nav-text); font-size:13.5px; font-weight:500; }}
[data-testid="stSidebar"] a[data-testid="stPageLink-NavLink"] span[data-testid="stIconMaterial"] {{ color:var(--nav-muted); }}
[data-testid="stSidebar"] [data-testid="stPageLink"] {{ margin-bottom:-8px; }}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{ gap:.55rem; }}
.airm-brand {{ display:flex; align-items:center; gap:10px; padding:2px 6px 8px; }}
.airm-brand-mark {{ width:30px; height:30px; border-radius:7px; background:#2b59c3; display:grid; place-items:center;
  color:#fff; font-weight:700; font-size:12.5px; letter-spacing:.02em; }}
.airm-brand-name {{ color:#f3f6fb; font-weight:650; font-size:14.5px; line-height:1.1; }}
.airm-brand-sub {{ color:var(--nav-muted); font-size:11.5px; }}
.airm-nav-label {{ color:var(--nav-muted); font-size:10.5px; font-weight:600; letter-spacing:.08em; text-transform:uppercase; padding:10px 10px 0; }}
.airm-nav-active {{ display:flex; align-items:center; gap:10px; padding:3px 10px; border-radius:6px; background:var(--nav-active);
  color:#ffffff; font-size:13.5px; font-weight:600; margin:0; min-height:32px; box-shadow:inset 2px 0 0 #7ea2f2; }}
.airm-nav-text {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; min-width:0; }}
.airm-nav-count {{ flex:none;  margin-left:auto; background:#a01c3a; color:#fff; border-radius:999px; font-size:11px; padding:0 7px; line-height:18px; font-weight:600; }}
.airm-nav-active .material-symbols-rounded {{ font-family:'Material Symbols Rounded'; font-size:20px; color:#9db8f5; font-weight:normal;
  font-style:normal; line-height:1; letter-spacing:normal; text-transform:none; white-space:nowrap; -webkit-font-feature-settings:'liga'; }}
.airm-user {{ display:flex; gap:10px; align-items:center; padding:12px 6px 6px; border-top:1px solid rgba(255,255,255,.07); margin-top:12px; }}
.airm-avatar {{ width:32px; height:32px; border-radius:50%; background:#1f3a6b; color:#dce6fb; display:grid; place-items:center;
  font-size:12px; font-weight:650; flex:none; }}
.airm-user-name {{ color:#eef2f8; font-size:13px; font-weight:600; line-height:1.2; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.airm-user-email {{ color:var(--nav-muted); font-size:11.5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:180px; }}
[data-testid="stSidebar"] .stButton button {{ background:transparent; border:1px solid rgba(255,255,255,.1); color:var(--nav-text); }}
[data-testid="stSidebar"] .stButton button:hover {{ border-color:rgba(255,255,255,.22); color:#fff; background:var(--nav-hover); }}

/* Top bar & page header */
.airm-crumbs {{ color:var(--text-3); font-size:12.5px; padding-top:6px; }}
.airm-crumbs b {{ color:var(--text-2); font-weight:500; }}
.airm-page-head {{ margin:6px 0 18px; }}
.airm-page-head h1 {{ font-size:26px; font-weight:650; margin:0; padding:0; color:var(--text); line-height:1.25; }}
.airm-page-head p {{ color:var(--text-2); margin:4px 0 0; font-size:14px; }}
.airm-divider {{ height:1px; background:var(--border); margin:2px 0 18px; }}

/* Cards */
div[class*="st-key-card"] {{ background:var(--surface); border:1px solid var(--border); border-radius:10px; padding:16px 18px 14px;
  box-shadow:var(--shadow); }}
.airm-card-title {{ font-size:14px; font-weight:600; color:var(--text); margin:0; }}
.airm-card-sub {{ font-size:12.5px; color:var(--text-3); margin:2px 0 8px; }}
.airm-section {{ display:flex; align-items:baseline; gap:10px; margin:22px 0 10px; }}
.airm-section h3 {{ font-size:15px; font-weight:600; margin:0; padding:0; color:var(--text); }}
.airm-scope {{ display:inline-flex; align-items:center; gap:6px; font-size:11.5px; font-weight:500; color:var(--text-2);
  background:var(--muted-bg); border:1px solid var(--border); border-radius:999px; padding:2px 9px; }}
.airm-scope.model {{ color:var(--accent-ink); background:var(--accent-soft); border-color:transparent; }}
.airm-scope i {{ width:6px; height:6px; border-radius:50%; background:currentColor; display:inline-block; opacity:.8; }}

/* Metric strip */
.airm-strip {{ margin-bottom:14px; display:grid; grid-template-columns:repeat(var(--cols), minmax(0,1fr)); background:var(--surface);
  border:1px solid var(--border); border-radius:10px; box-shadow:var(--shadow); overflow:hidden; }}
.airm-metric {{ padding:14px 18px 13px; border-left:1px solid var(--border); min-width:0; }}
.airm-metric:first-child {{ border-left:0; }}
.airm-metric-label {{ font-size:12.5px; color:var(--text-2); font-weight:500; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.airm-metric-value {{ font-size:24px; font-weight:650; color:var(--text); margin-top:4px; letter-spacing:-.02em; font-variant-numeric:tabular-nums; }}
.airm-metric-value small {{ font-size:13px; color:var(--text-3); font-weight:500; margin-left:3px; }}
.airm-metric-note {{ font-size:12px; color:var(--text-3); margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
@media (max-width: 1100px) {{ .airm-strip {{ grid-template-columns:repeat(min(var(--cols),3), minmax(0,1fr)); }}
  .airm-metric:nth-child(4) {{ border-left:0; }} .airm-metric:nth-child(n+4) {{ border-top:1px solid var(--border); }} }}
@media (max-width: 700px) {{ .airm-strip {{ grid-template-columns:repeat(2, minmax(0,1fr)); }} }}

/* Badges */
.airm-badge {{ display:inline-flex; align-items:center; gap:6px; padding:2px 9px; border-radius:999px; font-size:11.5px;
  font-weight:600; letter-spacing:.02em; line-height:1.6; white-space:nowrap; }}
.airm-badge i {{ width:7px; height:7px; border-radius:50%; display:inline-block; }}
.airm-badge.neutral {{ background:var(--muted-bg); color:var(--text-2); }}

/* Result panel */
.airm-kv {{ display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:0; border-top:1px solid var(--border); margin-top:6px; }}
.airm-kv > div {{ padding:10px 2px; border-bottom:1px solid var(--border); }}
.airm-kv > div:nth-child(odd) {{ padding-right:14px; }}
.airm-kv span {{ display:block; font-size:12px; color:var(--text-3); }}
.airm-kv b {{ display:block; font-size:14px; color:var(--text); font-weight:600; margin-top:2px; font-variant-numeric:tabular-nums; }}
.airm-reco {{ border-radius:8px; padding:12px 14px; margin:12px 0 4px; border:1px solid var(--border); }}
.airm-reco-label {{ font-size:11.5px; font-weight:600; text-transform:uppercase; letter-spacing:.06em; }}
.airm-reco-title {{ font-size:15px; font-weight:650; margin-top:3px; color:var(--text); }}
.airm-reco p {{ margin:3px 0 0; font-size:13px; color:var(--text-2); }}
.airm-note {{ font-size:12.5px; color:var(--text-2); background:var(--surface-2); border:1px solid var(--border); border-left:3px solid var(--accent);
  border-radius:6px; padding:10px 12px; margin:10px 0; line-height:1.5; }}
.airm-note b {{ color:var(--text); }}

/* Empty state */
.airm-empty {{ text-align:center; padding:30px 20px 14px; }}
.airm-empty-icon {{ font-family:'Material Symbols Rounded'; font-size:30px; color:var(--text-3); line-height:1; }}
.airm-empty h4 {{ font-size:15px; font-weight:600; margin:10px 0 4px; padding:0; color:var(--text); }}
.airm-empty p {{ font-size:13px; color:var(--text-2); margin:0 auto; max-width:420px; }}

/* Timeline */
.airm-timeline {{ list-style:none; margin:0; padding:0; }}
.airm-timeline li {{ position:relative; padding:0 0 12px 18px; font-size:13px; color:var(--text); }}
.airm-timeline li:before {{ content:""; position:absolute; left:3px; top:6px; width:7px; height:7px; border-radius:50%; background:var(--border-strong); }}
.airm-timeline li:after {{ content:""; position:absolute; left:6px; top:15px; bottom:0; width:1px; background:var(--border); }}
.airm-timeline li:last-child:after {{ display:none; }}
.airm-timeline span {{ display:block; color:var(--text-3); font-size:11.5px; }}
.airm-notebox {{ background:var(--surface-2); border:1px solid var(--border); border-radius:8px; padding:9px 11px; margin-bottom:8px; font-size:13px; color:var(--text);
  white-space:pre-wrap; word-break:break-word; }}
.airm-notebox span {{ display:block; color:var(--text-3); font-size:11.5px; margin-bottom:3px; white-space:normal; }}

/* KPI tiles (clickable through a tertiary button) */
div[class*="st-key-kpi-"] {{ background:var(--surface); border:1px solid var(--border); border-radius:10px; padding:13px 16px 6px;
  box-shadow:var(--shadow); gap:0; min-height:100%; }}
div[class*="st-key-kpi-"]:hover {{ border-color:var(--border-strong); }}
div[class*="st-key-kpi-"] .stButton button {{ padding:0; min-height:24px; font-size:12.5px; color:var(--accent-ink); }}
div[class*="st-key-kpi-"] .stMarkdown div {{ margin-bottom:0 !important; }}  /* Streamlit pulls markdown up by -1rem */
div[class*="st-key-kpi-"] .stButton {{ margin-top:4px; }}
.airm-kpi-label {{ display:flex; align-items:center; gap:7px; font-size:12.5px; color:var(--text-2); font-weight:500; white-space:nowrap;
  overflow:hidden; text-overflow:ellipsis; }}
.airm-kpi-label i {{ width:8px; height:8px; border-radius:2px; display:inline-block; flex:none; }}
.airm-kpi-value {{ font-size:26px; font-weight:650; color:var(--text); letter-spacing:-.02em; font-variant-numeric:tabular-nums; margin-top:2px; line-height:1.25; }}
.airm-kpi-note {{ font-size:12px; color:var(--text-3); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}

/* Lists inside cards (alerts, cases, activity) */
.airm-list {{ margin:2px 0 0; }}
.airm-row {{ display:flex; align-items:center; gap:10px; padding:9px 2px; border-top:1px solid var(--border); font-size:13px; color:var(--text); min-width:0; }}
.airm-row:first-child {{ border-top:0; }}
.airm-row .grow {{ flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
.airm-row .sub {{ color:var(--text-3); font-size:12px; white-space:nowrap; }}
.airm-row .id {{ font-family:'JetBrains Mono', ui-monospace, monospace; font-size:12.5px; font-weight:500; color:var(--text); }}
.airm-meta {{ display:flex; flex-wrap:wrap; gap:6px 16px; font-size:12.5px; color:var(--text-3); margin:4px 0 2px; }}
.airm-meta b {{ color:var(--text-2); font-weight:500; }}
.airm-bulk {{ display:flex; align-items:center; gap:10px; font-size:13px; color:var(--text-2); }}
.airm-bulk b {{ color:var(--text); }}
.airm-progress {{ height:6px; border-radius:999px; background:var(--muted-bg); overflow:hidden; margin-top:6px; }}
.airm-progress > div {{ height:100%; border-radius:999px; background:var(--accent); }}
.airm-delta-up {{ color:{p['risk_ink']['LOW']}; font-weight:600; }}
.airm-delta-down {{ color:{p['risk_ink']['CRITICAL']}; font-weight:600; }}
.airm-status-dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:6px; vertical-align:middle; }}
.airm-compare {{ width:100%; border-collapse:collapse; font-size:13px; font-variant-numeric:tabular-nums; }}
.airm-compare th {{ text-align:right; font-weight:500; color:var(--text-3); font-size:12px; padding:6px 8px; border-bottom:1px solid var(--border); }}
.airm-compare th:first-child, .airm-compare td:first-child {{ text-align:left; padding-left:0; }}
.airm-compare td {{ text-align:right; padding:7px 8px; border-bottom:1px solid var(--border); color:var(--text); }}
.airm-compare tr:last-child td {{ border-bottom:0; }}
.airm-compare td.muted {{ color:var(--text-3); }}

/* Widgets */
.stButton button, .stDownloadButton button, [data-testid="stFormSubmitButton"] button {{ font-weight:550; }}
[data-testid="stTabs"] [data-baseweb="tab-list"] {{ gap:18px; border-bottom:1px solid var(--border); }}
[data-testid="stTabs"] [data-baseweb="tab"] {{ padding:6px 0; font-weight:500; }}
[data-testid="stExpander"] details {{ border-radius:8px; background:var(--surface); }}
[data-testid="stFileUploaderDropzone"] {{ background:var(--surface); border:1.5px dashed var(--border-strong); border-radius:10px; padding:26px; }}
[data-testid="stDataFrame"] {{ border-radius:8px; }}
[data-testid="stCaptionContainer"] {{ color:var(--text-3); }}
</style>
"""
    st.html(css)


def plotly_layout(height: int = 280, **overrides) -> dict:
    p = palette()
    layout = dict(
        height=height,
        margin=dict(l=8, r=12, t=8, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, -apple-system, Segoe UI, sans-serif", size=12, color=p["text_2"]),
        hoverlabel=dict(bgcolor=p["surface"], bordercolor=p["border_strong"], font=dict(color=p["text"], size=12)),
        xaxis=dict(automargin=True, gridcolor=p["grid"], zeroline=False, linecolor=p["border"], tickcolor=p["border"], ticks=""),
        yaxis=dict(automargin=True, gridcolor=p["grid"], zeroline=False, linecolor=p["border"], ticks=""),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=12, color=p["text_2"])),
        bargap=0.28,
    )
    layout.update(overrides)
    return layout


PLOTLY_CONFIG = {"displayModeBar": False, "responsive": True}
