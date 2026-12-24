"""Tests for the non-importing type coverage inventory."""
from tools.type_audit import public_gaps


def test_public_api_gaps(tmp_path):
    p = tmp_path / "sample.py"
    p.write_text(
        'def ready(a: int) -> int:\n    """Documented."""\n    return a\n'
        'def missing(a, *, b):\n    return a\n'
        'def _private():\n    pass\n'
        'class API:\n'
        '    def method(self, *args, **kwargs) -> None:\n'
        '        """Documented."""\n        pass\n'
    )
    assert public_gaps(p) == (3, [
        "missing: a, b, return, docstring",
        "API.method: args, kwargs",
    ])
