"""Helpers for keeping optional research filters consistent with live configuration."""
import pandas as pd


def passes_optional_upper_bound(value, maximum):
    """Pass when the upper bound is disabled or the value is missing; otherwise enforce it."""
    return maximum is None or bool(pd.isna(value) or value <= maximum)
