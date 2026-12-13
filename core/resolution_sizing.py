# Shared numeric controls and validation for Advanced media and character panels.

import math


def number(label, default, minimum, maximum, step=1):
    return {"label": label, "default": default, "min": minimum, "max": maximum, "step": step}


def require_fields(value, required, optional=(), name="Configuration"):
    if not isinstance(value, dict) or not set(required) <= value.keys() or set(value) - set(required) - set(optional):
        raise ValueError(f"{name} has missing or unsupported fields.")


def require_number(value, field):
    if (type(value) not in (int, float) or not field["min"] <= value <= field["max"]
            or not math.isfinite(value)
            or (field["step"] == 1 and int(value) != value)):
        raise ValueError(f"{field['label']} must be {'an integer ' if field['step'] == 1 else ''}between {field['min']} and {field['max']}.")
    return value


def require_choice(value, choices, label):
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{label}: select one of {', '.join(choices)}.")
