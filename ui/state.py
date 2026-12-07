"""Per-run access to the signed-in user and the cached model bundle."""
from __future__ import annotations

import streamlit as st

from services.auth import User
from services.inference import ArtifactError, ModelBundle, load_bundle


@st.cache_resource(show_spinner="Loading model artifacts…")
def _cached_bundle() -> ModelBundle:
    return load_bundle()


def bundle() -> ModelBundle:
    try:
        return _cached_bundle()
    except ArtifactError as exc:
        st.error(f"Model artifacts are unavailable: {exc}")
        st.info("Restore the files in models/ and reports/metrics/, then restart the app.")
        st.stop()


def user() -> User:
    return st.session_state["user"]
