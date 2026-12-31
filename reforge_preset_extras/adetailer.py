"""Bind ADetailer-reForge's visible widgets and the State used by generation."""

import math
import sys
from copy import deepcopy

_GUIDANCE = "ad_controlnet_guidance_start_end"
_GLOBALS = ("enabled", "skip_img2img")
_SWITCHES = {
    "ad_checkpoint": "ad_use_checkpoint",
    "ad_vae": "ad_use_vae",
    "ad_modules": "ad_use_modules",
    "ad_sampler": "ad_use_sampler",
    "ad_scheduler": "ad_use_sampler",
}


def discover(runner):
    """Resolve by State identity while ADetailer's build-time registry still exists."""
    script = runner.script("ADetailer")
    if script is None:
        return None
    ui = sys.modules.get("lib_adetailer.ui")
    try:
        enable, skip, *states = script.controls
        registry = {id(state): widgets for state, widgets in ui._TAB_STATES}
        tabs = [(state, registry[id(state)]) for state in states]
        names = ui.ALL_ARGS.attrs
        if not tabs or not {"ad_tab_enable", "ad_model", _GUIDANCE}.issubset(names):
            raise ValueError("Missing ADetailer controls")
        return _Adapter(enable, skip, tabs, names, getattr(script, "get_module_settings", None))
    except (KeyError, AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Unsupported ADetailer-reForge controls") from exc


def _number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def _unused_choice(name, tab, module_settings):
    if name in _SWITCHES and tab.get(_SWITCHES[name]) is False:
        return True
    if name == "ad_controlnet_module":
        return tab.get("ad_controlnet_model") in ("None", "Passthrough")
    if name == "ad_modules" and tab.get("ad_use_modules") is True:
        return tab.get("ad_use_checkpoint") is False
    if name != "ad_vae" or not callable(module_settings):
        return False

    # ADetailer classifies encoder and VAE names at runtime. A module VAE wins.
    modules = tab.get("ad_modules")
    return (
        tab.get("ad_use_checkpoint") is True
        and tab.get("ad_use_modules") is True
        and isinstance(modules, list)
        and all(isinstance(x, str) for x in modules)
        and module_settings(modules).get("sd_vae", "Automatic") != "Automatic"
    )


def _validate(name, widget, tab, active, module_settings):
    value = tab[name]
    default = widget.value
    if name == _GUIDANCE:
        if (isinstance(value, (list, tuple)) and len(value) == 2
                and all(_number(x) and 0 <= x <= 1 for x in value)):
            return list(value)
    elif hasattr(widget, "choices"):
        choices = [c[1] if isinstance(c, (list, tuple)) else c for c in widget.choices]
        multi = name == "ad_modules"
        items = value if multi else [value]
        if isinstance(items, list) and all(isinstance(x, str) for x in items):
            if all(x in choices for x in items):
                return deepcopy(value)
        # An unused override can refer to a model removed since capture.
        if not active or _unused_choice(name, tab, module_settings):
            return "None" if name == "ad_model" else deepcopy(default)
    elif type(default) is bool and type(value) is bool:
        return value
    elif _number(default) and _number(value):
        if widget.minimum <= value <= widget.maximum:
            if isinstance(widget.step, float) or int(value) == value:
                return value
    elif isinstance(default, str) and isinstance(value, str):
        return value
    raise ValueError(f"Invalid or unavailable {name}")


class _Adapter:
    def __init__(self, enable, skip, tabs, names, module_settings):
        self.module_settings = module_settings
        self.components = {"enabled": enable, "skip_img2img": skip}
        self.tabs = []
        for i, (state, widgets) in enumerate(tabs):
            fields = {name: getattr(widgets, name) for name in names}
            self.tabs.append(fields)
            self.components[f"{i}.state"] = state
            self.components.update({f"{i}.{k}": v for k, v in fields.items()})
            if sliders := getattr(widgets, "guidance_sliders", None):
                self.components[f"{i}.guidance_start"], self.components[f"{i}.guidance_end"] = sliders

    def capture(self, values):
        """Read the sliders themselves even if a preceding change event is queued."""
        try:
            payload = {key: values[key] for key in _GLOBALS}
            payload["tabs"] = []
            for i, fields in enumerate(self.tabs):
                tab = {key: values[f"{i}.{key}"] for key in fields}
                if f"{i}.guidance_start" in self.components:
                    tab[_GUIDANCE] = [values[f"{i}.guidance_start"], values[f"{i}.guidance_end"]]
                payload["tabs"].append(tab)
        except KeyError as exc:
            raise ValueError("Incomplete ADetailer capture") from exc
        return self._checked(payload)

    def _checked(self, payload):
        if (not isinstance(payload, dict) or set(payload) != {*_GLOBALS, "tabs"}
                or any(type(payload[k]) is not bool for k in _GLOBALS)
                or not isinstance(payload["tabs"], list) or not payload["tabs"]):
            raise ValueError("Invalid ADetailer settings")

        tabs = []
        for i, tab in enumerate(payload["tabs"]):
            if not isinstance(tab, dict) or tab.keys() != self.tabs[0].keys():
                raise ValueError(f"Incompatible fields on ADetailer tab {i + 1}")
            # ADetailerArgs.need_skip() also skips a checked tab without a detector.
            active = payload["enabled"] and tab["ad_tab_enable"] is not False and tab["ad_model"] != "None"
            if i >= len(self.tabs):
                if active:
                    raise ValueError(f"Missing ADetailer tab {i + 1}")
                continue
            tabs.append({
                name: _validate(name, widget, tab, active, self.module_settings)
                for name, widget in self.tabs[i].items()
            })
        return {**payload, "tabs": tabs}

    def restore(self, payload, warn):
        try:
            checked = self._checked(payload)
        except ValueError as exc:
            warn(f"{exc}. ADetailer disabled for this preset.")
            return {"enabled": False}

        updates = {k: checked[k] for k in _GLOBALS}
        for i, fields in enumerate(self.tabs):
            if i < len(checked["tabs"]):
                tab = checked["tabs"][i]
            else:
                # Never leave an extra detector enabled from a previous profile.
                tab = {key: deepcopy(w.value) for key, w in fields.items()}
                tab["ad_tab_enable"] = False
            tab[_GUIDANCE] = tuple(tab[_GUIDANCE])
            if f"{i}.guidance_start" in self.components:
                updates[f"{i}.guidance_start"], updates[f"{i}.guidance_end"] = tab[_GUIDANCE]
            updates.update({f"{i}.{name}": value for name, value in tab.items()})
            updates[f"{i}.state"] = dict(tab, is_api=())
        return updates
