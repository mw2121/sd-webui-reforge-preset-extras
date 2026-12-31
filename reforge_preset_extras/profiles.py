"""Lossless storage. Interpret the extension namespace only on capture or apply."""

from copy import deepcopy

KEY = "preset_extras"
MISSING = object()


def preserve(source, normalized):
    """Keep opaque data even when reForge rewrites an unrelated profile."""
    if isinstance(source, dict) and KEY in source:
        normalized[KEY] = deepcopy(source[KEY])
    return normalized


def _tabs(envelope):
    if (not isinstance(envelope, dict)
            or type(envelope.get("version")) is not int
            or envelope["version"] != 1
            or not isinstance(envelope.get("tabs"), dict)
            or not all(isinstance(item, dict) for item in envelope["tabs"].values())):
        raise ValueError("Unsupported preset_extras data. Check its version and tabs.")
    return envelope["tabs"]


def combine(previous, tab, captured):
    """Merge one tab. A missing adapter must not erase its saved settings."""
    if not captured:
        return MISSING if previous is MISSING else deepcopy(previous)
    data = {"version": 1, "tabs": {}} if previous is MISSING else deepcopy(previous)
    current = _tabs(data).setdefault(tab, {})
    for name, value in captured.items():
        if value is None:  # The user switched to an unrelated script.
            current.pop(name, None)
            continue
        updated = deepcopy(value)
        if name == "adetailer" and isinstance(current.get(name), dict):
            # Max Tabs hides passes without removing them from the saved profile.
            saved = current[name].get("tabs")
            visible = updated.get("tabs")
            if isinstance(saved, list) and isinstance(visible, list):
                visible.extend(saved[len(visible):])
        current[name] = updated
    return data


def eligible(preset, current_tab):
    """Native tab_updates can be empty even when the tab is a valid target."""
    if KEY not in preset:
        return {}
    allowed = preset.get("target_tabs", ("txt2img", "img2img"))
    return {
        name: data for name, data in _tabs(preset[KEY]).items()
        if name in allowed and (not current_tab or current_tab == name)
    }
