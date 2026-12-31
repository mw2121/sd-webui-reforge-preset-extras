"""Native reForge X/Y/Z Size profiles, without storing script or option indices."""

import csv
import re
from dataclasses import dataclass
from io import StringIO

TITLE = "X/Y/Z plot"
AXES = {"x_type": "Size", "y_type": "Nothing", "z_type": "Nothing"}
SIZE = re.compile(r"[0-9]+[ \t]*x[ \t]*[0-9]+")


def _choices(component):
    # Gradio accepts both plain strings and (display label, value) pairs.
    return [item[1] if isinstance(item, (list, tuple)) else item
            for item in component.choices]


def _sizes(text):
    if isinstance(text, str):
        try:
            rows = csv.reader(StringIO(text), skipinitialspace=True)
            cells = [cell.strip() for row in rows for cell in row]
        except csv.Error as exc:
            raise ValueError("Invalid X/Y/Z size CSV.") from exc
        # A trailing comma makes reForge use the base size in the last cell.
        if text.rstrip().endswith(",") and cells and not cells[-1]:
            cells.pop()
        if cells and all(SIZE.fullmatch(cell) and all(int(n) > 0 for n in cell.split("x"))
                         for cell in cells):
            return text
    raise ValueError("X values must be comma-separated sizes such as 1216x832,832x1216.")


@dataclass
class SizePlot:
    components: dict

    def capture(self, values):
        def selected(key):
            index = values.get(key)
            choices = _choices(self.components[key])
            if type(index) is not int or not 0 <= index < len(choices):
                raise ValueError(f"Invalid X/Y/Z selection for {key}.")
            return choices[index]

        script = selected("script")
        if script == "None":
            return {"enabled": False}
        if script != TITLE:
            return None
        if any(selected(key) != label for key, label in AXES.items()):
            raise ValueError("Only X = Size with Y and Z = Nothing can be captured.")
        return {"enabled": True, "x_values": _sizes(values.get("x_values"))}

    def restore(self, payload, warn):
        try:
            if (isinstance(payload, dict) and payload.get("enabled") is True
                    and payload.keys() == {"enabled", "x_values"}):
                updates = {"script": TITLE, **AXES, "x_values": _sizes(payload["x_values"])}
            elif isinstance(payload, dict) and payload.get("enabled") is False and len(payload) == 1:
                updates = {"script": "None"}
            else:
                raise ValueError("Invalid X/Y/Z Size profile.")
            for key, value in updates.items():
                if key != "x_values" and value not in _choices(self.components[key]):
                    raise ValueError(f"X/Y/Z option {value!r} is unavailable.")
            return updates
        except ValueError as exc:
            warn(str(exc))
            return {}


def discover(runner):
    plot = runner.script(TITLE)
    if plot is None:
        return None
    # Infotext names distinguish X's textbox from the identically labelled multiselect.
    names = {"X Type": "x_type", "X Values": "x_values", "Y Type": "y_type", "Z Type": "z_type"}
    components = {names[name]: widget for widget, name in (plot.infotext_fields or ())
                  if name in names}
    if not runner.inputs or components.keys() != set(names.values()):
        raise ValueError("Incomplete reForge X/Y/Z plot controls.")
    # Gradio dispatches a hidden axis's change event as it walks the outputs.
    # reForge then echoes the textbox into itself, so publish its new value first.
    return SizePlot({"x_values": components["x_values"], **components, "script": runner.inputs[0]})
