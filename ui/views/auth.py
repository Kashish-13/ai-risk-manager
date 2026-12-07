"""Sign-in and account-creation screen."""
from __future__ import annotations

import streamlit as st

from services import auth
from ui.components import html, pct
from ui.state import bundle

_PANEL_CSS = """
<style>
[data-testid="stMainBlockContainer"] { max-width:1180px; padding-top:2.2rem; }
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"] { display:none; }
.airm-auth-panel { background:#0c1a2e; border-radius:14px; padding:38px 40px; color:#c7d0de; position:relative; overflow:hidden;
  background-image:linear-gradient(rgba(255,255,255,.035) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,.035) 1px, transparent 1px);
  background-size:36px 36px; }
.airm-auth-panel h2 { color:#f4f7fb; font-size:30px; line-height:1.18; font-weight:650; letter-spacing:-.02em; margin:36px 0 12px; padding:0; }
.airm-auth-panel p.lead { color:#a7b3c6; font-size:14.5px; line-height:1.6; max-width:440px; margin:0; }
.airm-scale { margin:34px 0 8px; background:rgba(12,26,46,.86); border:1px solid rgba(255,255,255,.08); border-radius:10px; padding:16px 18px; }
.airm-scale-title { font-size:11px; letter-spacing:.08em; text-transform:uppercase; color:#7f8ca3; font-weight:600; }
.airm-scale-bar { display:grid; grid-template-columns:30fr 30fr 20fr 20fr; gap:3px; margin:12px 0 6px; }
.airm-scale-bar div { height:8px; border-radius:2px; }
.airm-scale-legend { display:grid; grid-template-columns:30fr 30fr 20fr 20fr; gap:3px; font-size:11.5px; color:#a7b3c6; }
.airm-scale-legend span b { color:#e7ecf4; font-weight:600; display:block; font-size:11px; letter-spacing:.04em; }
.airm-steps { margin-top:14px; display:grid; gap:10px; }
.airm-step { display:flex; gap:12px; align-items:flex-start; background:rgba(12,26,46,.86); border:1px solid rgba(255,255,255,.07); border-radius:10px; padding:12px 14px; }
.airm-step-n { flex:none; width:22px; height:22px; border-radius:6px; background:rgba(126,162,242,.16); color:#a9c0f5; font-size:12px; font-weight:650;
  display:grid; place-items:center; }
.airm-step b { color:#eef2f8; font-size:13.5px; font-weight:600; display:block; }
.airm-step span { color:#93a0b4; font-size:12.5px; }
.airm-auth-foot { margin-top:22px; padding-top:14px; border-top:1px solid rgba(255,255,255,.08); font-size:12px; color:#7f8ca3; display:flex; justify-content:space-between; gap:12px; }
.airm-form-head h1 { font-size:24px; font-weight:650; margin:0; padding:0; }
.airm-form-head p { color:var(--text-2); margin:4px 0 18px; font-size:14px; }
.airm-fine { font-size:12px; color:var(--text-3); line-height:1.55; margin-top:14px; }
@media (max-width: 900px) { .airm-auth-panel { min-height:auto; } }
</style>
"""


def _panel() -> None:
    model = bundle()
    test = model.test_metrics
    html(
        '<div class="airm-auth-panel">'
        '<div class="airm-brand" style="padding:0"><div class="airm-brand-mark">RM</div><div><div class="airm-brand-name">AI Risk Manager</div>'
        '<div class="airm-brand-sub">Fraud risk operations</div></div></div>'
        '<h2>Score transaction risk.<br>Review what matters first.</h2>'
        '<p class="lead">A decision-support workspace for fraud analysts: model-estimated risk for each transaction, '
        'transparent severity bands, and an investigation queue with notes, status, and analyst verdicts.</p>'
        '<div class="airm-scale"><div class="airm-scale-title">Risk score bands (fraud probability × 100)</div>'
        '<div class="airm-scale-bar"><div style="background:#1f9d63"></div><div style="background:#ddac1e"></div>'
        '<div style="background:#c95d14"></div><div style="background:#d1385a"></div></div>'
        '<div class="airm-scale-legend"><span><b>LOW</b>0–29.99</span><span><b>MEDIUM</b>30–59.99</span>'
        '<span><b>HIGH</b>60–79.99</span><span><b>CRITICAL</b>80–100</span></div></div>'
        '<div class="airm-steps">'
        '<div class="airm-step"><div class="airm-step-n">1</div><div><b>Score</b><span>XGBoost pipeline estimates fraud probability from Amount and V1–V28.</span></div></div>'
        '<div class="airm-step"><div class="airm-step-n">2</div><div><b>Prioritise</b><span>High-risk and flagged analyses enter the review queue automatically.</span></div></div>'
        '<div class="airm-step"><div class="airm-step-n">3</div><div><b>Investigate</b><span>Record notes, status changes, and verdicts with a full audit trail.</span></div></div>'
        '</div>'
        f'<div class="airm-auth-foot"><span>Held-out test PR-AUC {pct(test["pr_auc"], 1)} · precision {pct(test["precision"], 1)} · recall {pct(test["recall"], 1)}</span>'
        '<span>OpenML 1597</span></div>'
        '</div>'
    )


def _sign_in() -> None:
    html('<div class="airm-form-head"><h1>Sign in</h1><p>Welcome back. Enter your details to open your workspace.</p></div>')
    with st.form("signin", border=False):
        email = st.text_input("Email", placeholder="name@company.com", autocomplete="email")
        password = st.text_input("Password", type="password", autocomplete="current-password")
        submitted = st.form_submit_button("Sign in", type="primary", width="stretch")
    if submitted:
        if problem := auth.email_problem(email):
            st.error(problem)
        elif not password:
            st.error("Enter your password.")
        else:
            try:
                with st.spinner("Signing in…"):
                    user = auth.authenticate(email, password)
                    token = auth.create_session(user.id)
            except auth.AuthError as exc:
                st.error(str(exc))
            else:
                st.session_state.clear()
                st.session_state["session_token"] = token
                st.session_state["landing_redirect"] = True
                st.rerun()
    left, right = st.columns([1.35, 1], vertical_alignment="center")
    left.caption("New to AI Risk Manager?")
    if right.button("Create an account", type="tertiary", key="to-signup"):
        st.session_state["auth_mode"] = "signup"
        st.rerun()


def _sign_up() -> None:
    html('<div class="airm-form-head"><h1>Create your account</h1><p>Set up a local analyst workspace in under a minute.</p></div>')
    with st.form("signup", border=False):
        name = st.text_input("Full name", placeholder="Priya Sharma", autocomplete="name", max_chars=80)
        email = st.text_input("Work email", placeholder="name@company.com", autocomplete="email")
        password = st.text_input("Password", type="password", autocomplete="new-password",
                                 help="At least 10 characters with uppercase, lowercase, and a number.")
        confirm = st.text_input("Confirm password", type="password", autocomplete="new-password")
        st.caption("Use 10+ characters with an uppercase letter, a lowercase letter, and a number.")
        submitted = st.form_submit_button("Create account", type="primary", width="stretch")
    if submitted:
        problems = []
        if len(" ".join(name.split())) < 2:
            problems.append("Enter your full name.")
        if problem := auth.email_problem(email):
            problems.append(problem)
        problems += auth.password_problems(password, email)
        if password != confirm:
            problems.append("Passwords do not match.")
        if problems:
            st.error("\n".join(f"- {p}" for p in problems))
        else:
            try:
                with st.spinner("Creating your account…"):
                    user = auth.register(email, name, password)
                    token = auth.create_session(user.id)
            except auth.AuthError as exc:
                st.error(str(exc))
            else:
                st.session_state.clear()
                st.session_state["session_token"] = token
                st.session_state["landing_redirect"] = True
                st.rerun()
    left, right = st.columns([1.35, 1], vertical_alignment="center")
    left.caption("Already have an account?")
    if right.button("Sign in instead", type="tertiary", key="to-signin"):
        st.session_state["auth_mode"] = "signin"
        st.rerun()


def render() -> None:
    st.html(_PANEL_CSS)
    panel, gap, form = st.columns([1.12, 0.12, 0.9])
    with panel:
        _panel()
    with form:
        st.space("large")
        if flash := st.session_state.pop("flash", None):
            st.info(flash)
        if st.session_state.get("auth_mode") == "signup":
            _sign_up()
        else:
            _sign_in()
        html('<div class="airm-fine"><b>Prototype authentication.</b> Accounts live in a local SQLite database with Argon2id-hashed '
             'passwords and server-side sessions (30-minute idle timeout). Reloading the browser tab ends the session. '
             'A public deployment requires a managed identity provider, HTTPS, and MFA.</div>')
