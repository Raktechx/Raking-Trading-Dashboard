import numpy as np
import pandas as pd

from raking.research import passes_optional_upper_bound


def test_disabled_optional_upper_bound_passes_values_and_missing_data():
    assert passes_optional_upper_bound(0.9, None)
    assert passes_optional_upper_bound(np.nan, None)


def test_enabled_optional_upper_bound_keeps_missing_data_non_blocking():
    assert passes_optional_upper_bound(0.54, 0.55)
    assert passes_optional_upper_bound(np.nan, 0.55)
    assert not passes_optional_upper_bound(0.56, 0.55)


def test_optional_upper_bound_maps_series_with_disabled_threshold():
    values = pd.Series([0.9, np.nan])
    assert values.map(lambda value: passes_optional_upper_bound(value, None)).tolist() == [True, True]
