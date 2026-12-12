"""Per-run access to the signed-in user and cached, read-only data (model and held-out scores)."""
from __future__ import annotations

import streamlit as st

from services.auth import User
from services.evaluation import EvaluationDataError, HeldoutScores, load_heldout
from services.inference import ArtifactError, ModelBundle, load_bundle


@st.cache_resource(show_spinner="Loading model artifacts…")
def _cached_bundle() -> ModelBundle:
    return load_bundle()


def bundle() -> ModelBundle:
    try:
        return _cached_bundle()
    except ArtifactError as exc:
        st.error(f"Model artifacts are unavailable: {exc}")
        st.info(exc.hint)
        st.stop()


@st.cache_resource(show_spinner="Loading held-out evaluation scores…")
def _cached_heldout(fingerprint: str) -> HeldoutScores:
    return load_heldout(expected_fingerprint=fingerprint)


def heldout() -> tuple[HeldoutScores | None, str | None]:
    """Held-out test probabilities for the loaded model, or (None, reason)."""
    try:
        return _cached_heldout(bundle().fingerprint), None
    except EvaluationDataError as exc:
        return None, str(exc)


def user() -> User:
    return st.session_state["user"]
