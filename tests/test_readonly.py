"""Safety guard: the app must never write to the treadmill.

Parses every Python file and fails if any code *calls* a BLE write method
(mentions in comments/docstrings are fine).
"""

import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
FORBIDDEN = {"write_gatt_char", "write_gatt_descriptor"}


def _called_names(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            yield f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
        if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN:
            yield node.attr  # also catches getattr-free references like `x = client.write_gatt_char`


def test_no_ble_writes_anywhere():
    files = list((ROOT / "cyberpad").rglob("*.py")) + list((ROOT / "discovery").rglob("*.py"))
    assert files
    for path in files:
        names = set(_called_names(ast.parse(path.read_text())))
        assert not (names & FORBIDDEN), f"{path} uses {names & FORBIDDEN}"


def test_control_point_never_subscribed():
    from cyberpad.ble import SKIP_SUBSCRIBE
    assert "2ad9" in SKIP_SUBSCRIBE
