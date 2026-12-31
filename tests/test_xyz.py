import unittest
from types import SimpleNamespace

from reforge_preset_extras import xyz


def fake_runner():
    selector = SimpleNamespace(choices=["None", "Another script", "X/Y/Z plot"])
    fields = []
    for axis in "XYZ":
        # The hidden multiselect has the same label as the textbox.
        choices = [(label, label) for label in ("Nothing", "Seed", "Size")]
        fields.append((SimpleNamespace(choices=choices), axis + " Type"))
        fields.append((SimpleNamespace(label=axis + " values"), axis + " Values"))
        fields.append((SimpleNamespace(label=axis + " values"), lambda p: []))
    plot = SimpleNamespace(infotext_fields=fields)
    return SimpleNamespace(inputs=[selector], script=lambda title: plot if title == "X/Y/Z plot" else None)


class SizePlotTests(unittest.TestCase):
    def setUp(self):
        self.runner = fake_runner()
        self.plot = xyz.discover(self.runner)
        self.inputs = dict(script=2, x_type=2, x_values="1216x832,", y_type=0, z_type=0)

    def test_discovery_uses_textbox_and_native_script_selector(self):
        self.assertIs(self.plot.components["script"], self.runner.inputs[0])
        self.assertIs(self.plot.components["x_values"], self.runner.script("X/Y/Z plot").infotext_fields[1][0])
        self.assertIsNone(xyz.discover(SimpleNamespace(script=lambda _: None)))

    def test_incomplete_bindings_are_rejected(self):
        self.runner.script("X/Y/Z plot").infotext_fields.pop(6)
        with self.assertRaises(ValueError):
            xyz.discover(self.runner)

    def test_capture_and_restore_use_labels_and_preserve_size_text(self):
        for text in ("1216x832,", "1216 x 832, 832x1216", "1024x1024"):
            payload = self.plot.capture(dict(self.inputs, x_values=text))
            self.assertEqual(payload, {"enabled": True, "x_values": text})
            self.assertEqual(self.plot.restore(payload, self.fail), {
                "script": "X/Y/Z plot", "x_type": "Size", "x_values": text,
                "y_type": "Nothing", "z_type": "Nothing",
            })

    def test_quoted_multiline_size_csv_round_trips_verbatim(self):
        text = '"1216x832", "832 x 1216"\r\n"1024x1024",'
        payload = self.plot.capture(dict(self.inputs, x_values=text))
        self.assertEqual(payload["x_values"], text)
        self.assertEqual(self.plot.restore(payload, self.fail)["x_values"], text)

    def test_off_is_explicit_and_other_scripts_are_not_captured(self):
        self.assertEqual(self.plot.capture({"script": 0}), {"enabled": False})
        self.assertEqual(self.plot.restore({"enabled": False}, self.fail), {"script": "None"})
        self.assertIsNone(self.plot.capture({"script": 1}))

    def test_unsupported_axes_or_invalid_selection_do_not_become_size_plots(self):
        for change in (dict(x_type=1), dict(y_type=1), dict(z_type=1),
                       dict(script=-1), dict(script=3), dict(script=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.plot.capture(dict(self.inputs, **change))

    def test_bad_sizes_are_rejected_on_both_paths(self):
        for text in ("", ",", "0x832", "1216x-1", "512x512,,", "512x512,abc", ["1x2"],
                     '512x512,"",832x1216', "512x512\r1024x1024"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    self.plot.capture(dict(self.inputs, x_values=text))
                self.assert_rejected({"enabled": True, "x_values": text})

    def test_invalid_payload_or_missing_option_cannot_select_a_script(self):
        for payload in (None, [], {}, {"enabled": 1}, {"enabled": True},
                        {"enabled": True, "x_values": "512x512", "script": "Another script"}):
            self.assert_rejected(payload)
        self.plot.components["x_type"].choices.pop()
        self.assert_rejected({"enabled": True, "x_values": "512x512"})

    def assert_rejected(self, payload):
        warnings = []
        self.assertEqual(self.plot.restore(payload, warnings.append), {})
        self.assertEqual(len(warnings), 1)
