"""Strict input validation shared by the service layer.

Booleans are rejected as numbers (``True`` is an ``int`` in Python), and
NaN / infinity are rejected everywhere a numeric value is accepted, so a
malformed request can never poison balances, prices or stored state.
"""
import math

from .errors import ValidationError


def require_number(value, field, *, minimum=None, maximum=None,
                   exclusive_minimum=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{field} must be a number")
    value = float(value)
    if not math.isfinite(value):
        raise ValidationError(f"{field} must be finite (NaN/infinity rejected)")
    if minimum is not None:
        if exclusive_minimum and value <= minimum:
            raise ValidationError(f"{field} must be greater than {minimum}")
        if not exclusive_minimum and value < minimum:
            raise ValidationError(f"{field} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise ValidationError(f"{field} must be at most {maximum}")
    return value


def require_string(value, field, *, min_len=1, max_len=500):
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string")
    value = value.strip()
    if len(value) < min_len:
        raise ValidationError(f"{field} must be at least {min_len} characters")
    if len(value) > max_len:
        raise ValidationError(f"{field} must be at most {max_len} characters")
    return value


def require_choice(value, field, choices):
    if value not in choices:
        raise ValidationError(f"{field} must be one of {sorted(choices)}")
    return value
