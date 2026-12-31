"""ADetailer component contracts. No host imports or model downloads."""
import json
import sys
import unittest
from types import SimpleNamespace as Box
from unittest.mock import patch

from reforge_preset_extras.adetailer import discover


def controls(split=True):
    def dropdown(value, *choices):
        return Box(value=value, choices=[(c, c) for c in choices])

    widgets = Box(
        ad_tab_enable=Box(value=True),
        ad_model=dropdown("None", "None", "face.pt", "hand.pt"),
        ad_prompt=Box(value=""),
        ad_use_checkpoint=Box(value=False),
        ad_checkpoint=dropdown("base", "base"),
        ad_modules=dropdown([], "vae", "text"),
        ad_confidence=Box(value=0.3, minimum=0.0, maximum=1.0, step=0.05),
        ad_steps=Box(value=20, minimum=1, maximum=150, step=1),
        ad_controlnet_guidance_start_end=Box(value=(0.0, 1.0), stateful=split),
    )
    names = tuple(vars(widgets))
    if split:
        widgets.guidance_sliders = Box(value=0.0), Box(value=1.0)
    return names, widgets


class ADetailerTests(unittest.TestCase):
    def setUp(self):
        self.names, self.widgets = controls()
        self.state = Box(stateful=True, value={"ad_model": "stale.pt"})
        other_state = Box(stateful=True, value=self.state.value)
        self.script = Box(controls=[Box(value=False), Box(value=False), self.state])
        self.runner = Box(script=lambda name: self.script if name == "ADetailer" else None)
        self.ui = Box(
            ALL_ARGS=Box(attrs=self.names),
            _TAB_STATES=[(other_state, controls()[1]), (self.state, self.widgets)],
        )
        modules = patch.dict(sys.modules, {"lib_adetailer.ui": self.ui})
        modules.start()
        self.addCleanup(modules.stop)
        self.adapter = discover(self.runner)
        self.live = {k: c.value for k, c in self.adapter.components.items()}
        self.live.update({
            "enabled": True,
            "skip_img2img": True,
            "0.ad_model": "face.pt",
            "0.ad_prompt": "two, lines\nwith punctuation: 近",
            "0.ad_modules": ["vae"],
            "0.guidance_start": 0.15,
            "0.guidance_end": 0.85,
        })
        self.saved = self.adapter.capture(self.live)

    def test_discovery_is_optional_and_matches_by_identity(self):
        self.assertIsNone(discover(Box(script=lambda _: None)))
        self.assertIs(self.adapter.components["0.ad_model"], self.widgets.ad_model)
        self.assertIs(self.adapter.components["0.state"], self.state)
        self.ui._TAB_STATES.clear()
        with self.assertRaises(ValueError):
            discover(self.runner)
        # The extension clears its transient list on app start.
        self.assertEqual(self.adapter.capture(self.live), self.saved)

    def test_round_trip_uses_widgets_and_restores_generation_state(self):
        payload = json.loads(json.dumps(self.saved))
        self.assertEqual(payload["tabs"][0]["ad_model"], "face.pt")
        self.assertNotIn("is_api", payload["tabs"][0])
        result = self.adapter.restore(payload, self.fail)
        self.assertTrue(result["skip_img2img"])
        self.assertEqual(result["0.ad_prompt"], self.live["0.ad_prompt"])
        self.assertEqual(result["0.guidance_start"], 0.15)
        self.assertEqual(result["0.guidance_end"], 0.85)
        self.assertEqual(result["0.ad_controlnet_guidance_start_end"], (0.15, 0.85))
        state = result["0.state"]
        self.assertEqual(state["is_api"], ())
        for name in self.names:
            self.assertEqual(state[name], result["0." + name])
        self.assertEqual(self.adapter.capture(result), payload)
        state["ad_modules"].append("text")
        self.assertEqual(self.live["0.ad_modules"], ["vae"])
        self.assertEqual(payload["tabs"][0]["ad_modules"], ["vae"])

    def test_range_slider_and_split_sliders_are_interchangeable(self):
        self.ui._TAB_STATES = [(self.state, controls(split=False)[1])]
        alternative = discover(self.runner)
        result = alternative.restore(self.saved, self.fail)
        self.assertNotIn("0.guidance_start", result)
        self.assertEqual(result["0.ad_controlnet_guidance_start_end"], (0.15, 0.85))
        self.assertEqual(alternative.capture(result), self.saved)

    def test_disabled_switches_and_tab_count_change(self):
        second = Box(stateful=True, value={})
        self.script.controls.append(second)
        self.ui._TAB_STATES.append((second, controls()[1]))
        two = discover(self.runner)
        updates = two.restore(self.saved, self.fail)
        self.assertFalse(updates["1.ad_tab_enable"])
        self.assertFalse(updates["1.state"]["ad_tab_enable"])
        updates["1.ad_tab_enable"] = True
        updates["1.ad_model"] = "hand.pt"
        captured = two.capture(updates)
        self.assertEqual(captured["tabs"][1]["ad_model"], "hand.pt")
        self.assertDisabled(captured)
        captured["enabled"] = False
        self.assertFalse(two.restore(captured, self.fail)["enabled"])

    def test_invalid_data_never_reaches_widgets(self):
        for name, value in [
            ("ad_model", "missing.pt"), ("ad_tab_enable", 1), ("ad_prompt", {"__type__": "update"}),
            ("ad_steps", 1.5), ("ad_confidence", float("nan")), ("ad_confidence", 2.0),
            ("ad_modules", ["missing"]), ("ad_modules", "vae"), ("ad_controlnet_guidance_start_end", [1]),
            ("ad_controlnet_guidance_start_end", [0, 2]), ("unrecognized", True),
        ]:
            with self.subTest(name=name, value=value):
                self.assertDisabled({**self.saved, "tabs": [{**self.saved["tabs"][0], name: value}]})
        for invalid in [None, {}, {"enabled": True}, {**self.saved, "tabs": []},
                        {**self.saved, "tabs": [{}]}, {**self.saved, "enabled": "True"}]:
            self.assertDisabled(invalid)

    def test_stale_inactive_checkpoint_does_not_block_valid_detector(self):
        self.saved["tabs"][0]["ad_checkpoint"] = "removed"
        result = self.adapter.restore(self.saved, lambda _: None)
        self.assertTrue(result["enabled"])
        self.assertEqual(result["0.ad_checkpoint"], "base")
        self.saved["tabs"][0]["ad_use_checkpoint"] = True
        self.assertDisabled(self.saved)

    def test_incomplete_capture_is_not_saved(self):
        del self.live["0.ad_prompt"]
        with self.assertRaises(ValueError):
            self.adapter.capture(self.live)

    def test_no_checkpoint_installed(self):
        widget = self.widgets.ad_checkpoint
        widget.choices = []
        widget.value = None
        self.live["0.ad_checkpoint"] = None
        saved = self.adapter.capture(self.live)
        self.assertIsNone(self.adapter.restore(saved, self.fail)["0.ad_checkpoint"])
        saved["tabs"][0]["ad_use_checkpoint"] = True
        self.assertDisabled(saved)

    def test_stale_disabled_detector_never_reselects_another_model(self):
        self.widgets.ad_model.value = "hand.pt"
        self.saved["tabs"][0].update(ad_tab_enable=False, ad_model="removed.pt")
        result = self.adapter.restore(self.saved, self.fail)
        self.assertEqual(result["0.ad_model"], "None")
        self.assertFalse(result["0.state"]["ad_tab_enable"])

    def test_none_detector_skips_stale_override(self):
        second = Box(stateful=True, value={})
        self.script.controls.append(second)
        self.ui._TAB_STATES.append((second, controls()[1]))
        adapter = discover(self.runner)
        unused = dict(self.saved["tabs"][0], ad_model="None", ad_use_checkpoint=True, ad_checkpoint="gone")
        self.saved["tabs"].append(unused)
        restored = adapter.restore(self.saved, self.fail)
        self.assertTrue(restored["enabled"])
        self.assertEqual(restored["0.state"]["ad_model"], "face.pt")
        self.assertEqual(restored["1.state"]["ad_model"], "None")
        self.assertEqual(restored["1.ad_checkpoint"], "base")

    def test_hidden_pass_only_blocks_a_running_detector(self):
        hidden = dict(self.saved["tabs"][0], ad_model="None")
        self.saved["tabs"].append(hidden)
        self.assertTrue(self.adapter.restore(self.saved, self.fail)["enabled"])
        hidden["ad_model"] = "hand.pt"
        self.assertDisabled(self.saved)
        self.saved["enabled"] = False
        self.assertFalse(self.adapter.restore(self.saved, self.fail)["enabled"])

    def _extend_controls(self, **widgets):
        vars(self.widgets).update(widgets)
        self.ui.ALL_ARGS.attrs = (*self.names, *widgets)
        self.adapter = discover(self.runner)

    def test_modules_require_checkpoint_override(self):
        self._extend_controls(ad_use_modules=Box(value=False))
        self.saved["tabs"][0].update(ad_use_modules=True, ad_modules=["removed"])
        result = self.adapter.restore(self.saved, self.fail)
        self.assertTrue(result["enabled"])
        self.assertEqual(result["0.state"]["ad_modules"], [])
        self.saved["tabs"][0]["ad_use_checkpoint"] = True
        self.assertDisabled(self.saved)

    def test_controlnet_module_only_matters_for_a_selected_model(self):
        self._extend_controls(
            ad_controlnet_model=Box(value="None", choices=["None", "Passthrough", "depth"]),
            ad_controlnet_module=Box(value="None", choices=["None", "depth-preprocessor"]),
        )
        tab = self.saved["tabs"][0]
        tab["ad_controlnet_module"] = "gone"
        for model in ("None", "Passthrough"):
            tab["ad_controlnet_model"] = model
            result = self.adapter.restore(self.saved, self.fail)
            self.assertTrue(result["enabled"])
            self.assertEqual(result["0.state"]["ad_controlnet_model"], model)
            self.assertEqual(result["0.ad_controlnet_module"], "None")
        tab["ad_controlnet_model"] = "depth"
        self.assertDisabled(self.saved)
        tab.update(ad_controlnet_model="removed", ad_controlnet_module="None")
        self.assertDisabled(self.saved)

    def test_active_module_vae_takes_priority_over_separate_vae(self):
        # The native classifier gives encoder labels priority over VAE labels.
        self.script.get_module_settings = lambda names: {"sd_vae": "vae" if "vae" in names else "Automatic"}
        self._extend_controls(
            ad_use_modules=Box(value=False),
            ad_use_vae=Box(value=False),
            ad_vae=Box(value="Automatic", choices=["Automatic", "vae", "text"]),
        )
        tab = self.saved["tabs"][0]
        tab.update(ad_use_checkpoint=True, ad_use_modules=True, ad_use_vae=True, ad_vae="gone")
        result = self.adapter.restore(self.saved, self.fail)
        self.assertEqual(result["0.state"]["ad_vae"], "Automatic")
        self.assertEqual(result["0.state"]["ad_modules"], ["vae"])
        for changes in ({"ad_modules": ["text"]}, {"ad_use_modules": False},
                        {"ad_use_checkpoint": False}, {"ad_modules": [["vae"]]}):
            self.assertDisabled({**self.saved, "tabs": [{**tab, **changes}]})

    def assertDisabled(self, payload):
        warnings = []
        self.assertEqual(self.adapter.restore(payload, warnings.append), {"enabled": False})
        self.assertTrue(warnings)
