"""Per-run access to the signed-in user and cached, read-only data (model, held-out scores, dataset)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from services.auth import User
from services.dataset import DatasetUnavailable, attach_scores, load_dataset
from services.evaluation import EvaluationDataError, HeldoutScores, load_heldout
from services.inference import ArtifactError, ModelBundle, load_bundle
from src.config import load_config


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


@st.cache_resource(show_spinner="Loading the labeled dataset (284,807 rows)…")
def _cached_dataset(fingerprint: str) -> pd.DataFrame:
    scores, _ = heldout()
    return attach_scores(load_dataset(load_config().primary_file), scores)


def dataset() -> tuple[pd.DataFrame | None, str | None]:
    try:
        return _cached_dataset(bundle().fingerprint), None
    except DatasetUnavailable as exc:
        return None, str(exc)


def user() -> User:
    return st.session_state["user"]
