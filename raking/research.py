"""Helpers for keeping optional research filters consistent with live configuration."""
from typing import Any

import pandas as pd


def passes_optional_upper_bound(value: Any, maximum: float | None) -> bool:
    """Pass when the upper bound is disabled or the value is missing; otherwise enforce it."""
    return maximum is None or bool(pd.isna(value) or value <= maximum)
