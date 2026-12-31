"""Run pinned reForge's real editor/saver/event functions with small UI stand-ins."""

import os
import sys
import tempfile
import unittest
from functools import wraps
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS
from unittest.mock import patch

from reforge_preset_extras import bridge
from reforge_preset_extras.profiles import KEY

ROOT = os.environ.get("REFORGE_ROOT")


class Event:
    def __init__(self, demo, fn=None, inputs=None, outputs=None, **kwargs):
        self.demo = demo
        self.fn = fn
        self.inputs = list(inputs or [])
        self.outputs = list(outputs or [])
        demo.fns[len(demo.fns)] = self

    def then(self, **kwargs):
        return Event(self.demo, **kwargs)

    success = then

    def run(self, *args):
        assert len(args) == len(self.inputs)
        result = self.fn(*args)
        assert len(result) == len(self.outputs), (self.fn, len(result), len(self.outputs))
        return result


class Widget:
    def __init__(self, demo, choices=()):
        self.demo = demo
        self._id = len(demo.blocks)
        self.choices = choices
        demo.blocks[self._id] = self

    def click(self, **kwargs):
        event = Event(self.demo, **kwargs)
        event.targets = [(self._id, "click")]
        self.event = event
        return event

    input = change = click


def read_module(root, path):
    module = ModuleType(Path(path).stem)
    filename = Path(root, path)
    exec(compile(filename.read_bytes(), str(filename), "exec"), vars(module))
    return module


@unittest.skipUnless(ROOT, "Set REFORGE_ROOT to an isolated reForge source checkout")
class NativeEvents(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(tmp.cleanup)
        self.warnings = []
        self.demo = NS(blocks={}, fns={})
        self.widget = lambda: Widget(self.demo)
        self.gr = NS(State=lambda *a, **kw: self.widget(), Warning=self.warnings.append,
                     Error=ValueError, update=lambda **kw: dict(__type__="update", **kw),
                     skip=lambda: {"__type__": "update"})
        shared = NS(opts=NS(reForge_preset="P"), data_path=tmp.name, cmd_opts=NS())
        family = NS(inputs=lambda: [], outputs=lambda: [],
                    checkpoint_sampling_profile=lambda: dict(known=False, mode="a1111"))
        modules = NS(shared=shared, paths_internal=NS(data_path=tmp.name), scripts=NS(),
                     model_dirs=NS(validate_output_dir=lambda p, **kw: NS(normalized=p)),
                     script_callbacks=NS(on_ui_tabs=lambda f: None), sd_models=None, sd_samplers=None,
                     sd_schedulers=None, shared_items=None, ui_common=None, ui_components=None)
        forge = NS(family_controls=family)
        fake = patch.dict(sys.modules, {"modules": modules, "modules_forge": forge, "gradio": self.gr})
        fake.start()
        self.addCleanup(fake.stop)
        self.host = h = forge.user_presets = read_module(ROOT, "modules_forge/user_presets.py")
        self.manager = m = read_module(ROOT, "extensions-builtin/reforge_presets_editor/scripts/presets_editor.py")
        h._hr_choices = lambda *args: {key: [] for key in h.HR_SELECTORS}
        h._preset_accepts_negative = lambda *args: True
        h._inline_choice_lists = lambda: [[]] * 6
        h.bind_schedule_fields = lambda *args: None
        m._model_choices = lambda: []
        self.runners = {}
        for tab in ("txt2img", "img2img"):
            h.bind_tab(tab, {"width": self.widget()})
            fields = [(Widget(self.demo, ["Nothing", "Size"]), label)
                      for label in ("X Type", "X Values", "Y Type", "Z Type")]
            plot = NS(infotext_fields=fields)
            runner = NS(inputs=[Widget(self.demo, ["None", "X/Y/Z plot"])],
                        script=lambda name, p=plot: p if name == "X/Y/Z plot" else None)
            self.runners[tab] = runner
            setattr(modules.scripts, "scripts_" + tab, runner)
        h.bind_tab("video", {"width": self.widget()})
        h.editor = e = m.PresetsEditorUI()
        for key in vars(e):
            setattr(e, key, self.widget())
        e.baseline = self.widget()
        e.target_tabs_comp = self.widget()
        e.form_fields = [self.widget() for _ in m._empty_field_values()]
        e.select.change(fn=lambda name: h.draft_fields(name, h.get_preset(name),
                        m._load_editor_form(h.get_preset(name))), inputs=[e.select], outputs=e.form_outputs())
        e.clear_btn.click(fn=lambda: [*m._dict_to_form(None), ""],
                          outputs=[*e.form_fields, e.json_preview, e.status])
        q = h.quickbar = NS()
        for key in ("dropdown inline_select inline_group status apply_btn save_name active_tab "
                    "save_btn refresh_btn inline_save_btn inline_save_apply_btn inline_delete_btn "
                    "inline_starters_btn inline_name inline_checkpoint inline_cfg inline_shift "
                    "inline_mu_res inline_ztsnr inline_neg_prompt inline_close_btn inline_clear_models_btn "
                    "inline_clear_hires_btn inline_clear_prompts_btn baseline").split():
            setattr(q, key, self.widget())
        q.inline_sigma_comps = []
        q.extra_fields = {key: self.widget() for key in (*h.INLINE_EXTRA_FIELDS, *h.HR_DYNAMIC_KEYS)}
        q.inline_fields = [self.widget() for _ in h._inline_values_from_preset({})]
        self.original = h.normalize_preset
        self.remove = bridge.install(h, modules.scripts, self.gr)
        self.addCleanup(self.remove)

    def bind(self):
        self.host.bind_demo(self.demo, NS(component_dict={}, text_settings=None), load_hooks=[])

    def capture(self, tab, old=None, sizes="1216x832,", extra=None):
        event = getattr(self.host.editor, "capture_" + {"txt2img": "t2i", "img2img": "i2i",
                                                       "video": "vid"}[tab] + "_btn").event
        values = {self.host.tabs[tab]["width"]: 832}
        values.update(extra or {})
        if tab in self.runners:
            runner = self.runners[tab]
            values[runner.inputs[0]] = 1
            fields = runner.script("X/Y/Z plot").infotext_fields
            values.update({comp: v for (comp, _), v in zip(fields, [1, sizes, 0, 0], strict=True)})
        return event.run(self.host.PRESET_TAB_UI_CHOICES, *[values[c] for c in event.inputs[1:-1]], old)

    def test_real_manager_drafts_persist_only_on_save(self):
        self.bind()
        h, e = self.host, self.host.editor
        self.assertEqual(len(e.clear_btn.event.run()), len(e.form_fields) + 2)
        first = self.capture("txt2img")
        other = self.capture("img2img", sizes="512x512")
        merged = self.capture("img2img", first[len(e.form_fields)-1])
        self.assertEqual(h.load_presets(), {})
        for name, result in [("P", merged), ("Other", other)]:
            vals = h._field_values(result[:len(e.form_fields)])
            e.new_btn.event.run(name, *vals)
        tabs = h.get_preset("P")[KEY]["tabs"]
        self.assertEqual(set(tabs), {"txt2img", "img2img"})
        self.assertEqual(set(h.get_preset("Other")[KEY]["tabs"]), {"img2img"})
        draft = e.select.event.run("P")
        vals = h._field_values(draft[:-2])
        e.save_btn.event.run("P", draft[-1], "Copy", *vals)
        self.assertEqual(h.get_preset("Copy")[KEY]["tabs"], tabs)
        e.dup_btn.event.run("Copy", "Duplicate")
        h.rename_preset("Duplicate", "Moved")
        self.assertEqual(h.get_preset("Moved")[KEY]["tabs"], tabs)
        self.assertTrue(h.delete_preset("Moved"))
        video = self.capture("video", vals[-1])
        e.save_btn.event.run("P", draft[-1], "", *h._field_values(video[:len(e.form_fields)]))
        self.assertEqual(h.get_preset("P")[KEY]["tabs"], tabs)
        h.upsert_preset("P", dict(h.get_preset("P"), width=1024))
        with self.assertRaisesRegex(ValueError, "changed"):
            e.save_btn.event.run("P", draft[-1], "", *vals)

    def test_recapture_does_not_keep_a_stale_plot(self):
        self.bind()
        h, editor = self.host, self.host.editor
        draft = self.capture("txt2img")
        fields = h._field_values(draft[:len(editor.form_fields)])
        editor.new_btn.event.run("Example", *fields)
        self.assertTrue(h.get_preset("Example")[KEY]["tabs"]["txt2img"]["xyz"]["enabled"])
        baseline = editor.select.event.run("Example")[-1]
        self.runners["txt2img"].inputs[0].choices[1] = "Unrelated"
        result = self.capture("txt2img", fields[-1])
        editor.save_btn.event.run("Example", baseline, "", *h._field_values(result[:len(fields)]))
        self.assertNotIn("xyz", h.get_preset("Example")[KEY]["tabs"]["txt2img"])
        apply = h.apply_preset("Example", apply_opts=False, current_prompts={})
        self.assertEqual(apply["tab_updates"]["txt2img"], {"width": 832})

    def test_opaque_preservation_and_recapture_rejection(self):
        self.bind()
        h = self.host
        for value in (None, {"version": 9, "__type__": "update", "value": 10}):
            h.upsert_preset("Unknown", {KEY: value})
            h.upsert_preset("Neighbor", {"width": 800})
            self.assertEqual(h.get_preset("Unknown")[KEY], value)
            with self.assertRaisesRegex(ValueError, "Unsupported"):
                self.capture("txt2img", {KEY: value})

    def quick_save(self, name="P"):
        event = self.host.quickbar.save_btn.event
        values = {run.inputs[0]: 0 for run in self.runners.values()}
        return event.run(name, "", "txt2img", *[values.get(c, 832) for c in event.inputs[3:]])

    def test_quick_save_aborts_on_a_transient_read_failure(self):
        self.check_failed_reads()

    def test_quick_save_keeps_native_fields_on_read_failure_in_fallback(self):
        self.host.editor.clear_btn.event.outputs = []
        self.check_failed_reads()

    def check_failed_reads(self):
        self.bind()
        h = self.host
        path = Path(h.presets_path())
        h.upsert_preset("P", {"target_tabs": ["img2img"], "img2img_denoising_strength": 0.66,
                              KEY: {"version": 1, "tabs": {"img2img": {"xyz": {"enabled": False}}}}})
        before = path.read_bytes()
        reads = 0
        real_open = open

        def fail_one_read(filename, mode="r", *args, **kwargs):
            nonlocal reads
            if mode == "r" and Path(filename) == path:
                reads += 1
                if reads == failed_read:
                    raise PermissionError("test read failure")
            return real_open(filename, mode, *args, **kwargs)

        # Native lookup, locked merge, then native conflict check.
        for failed_read in (1, 2, 3):
            with self.subTest(failed_read=failed_read), patch("builtins.open", side_effect=fail_one_read):
                reads = 0
                status = self.quick_save()[-1]
                self.assertEqual(path.read_bytes(), before)
                self.assertIn("preset-status-error", status)

    def test_quick_save_rejects_concurrent_edits_since_initial_lookup(self):
        self.check_concurrent_edits()

    def test_quick_save_rejects_concurrent_edits_in_fallback(self):
        self.host.editor.clear_btn.event.outputs = []
        self.check_concurrent_edits()

    def check_concurrent_edits(self):
        self.bind()
        h = self.host
        h.upsert_preset("P", {"img2img_denoising_strength": 0.61})
        capture = h.capture_from_ui

        def edit_during_capture(*args, **kwargs):
            h.upsert_preset("P", {"img2img_denoising_strength": 0.92})
            return capture(*args, **kwargs)

        with patch.object(h, "capture_from_ui", edit_during_capture):
            status = self.quick_save()[-1]
        self.assertEqual(h.get_preset("P")["img2img_denoising_strength"], 0.92)
        self.assertIn("preset-status-error", status)
        self.assertNotIn("preset-status-error", self.quick_save()[-1])

    def test_manager_save_preserves_destination_when_binding_is_inactive(self):
        h, e = self.host, self.host.editor
        e.clear_btn.event.outputs = []
        self.bind()
        extras = {"version": 7, "unrecognized": True}
        h.upsert_preset("P", {"width": 832, KEY: extras})
        draft = e.select.event.run("P")
        fields = h._field_values(draft[:-2])
        e.save_btn.event.run("P", draft[-1], "", *fields)
        self.assertEqual(h.get_preset("P").get(KEY), extras)

    def test_reinstall_survives_a_foreign_wrapper_retaining_the_old_hook(self):
        h = self.host
        original_count = len(h.editor.form_fields)
        extras = {"version": 1, "tabs": {"txt2img": {"xyz": {"enabled": False}}}}
        h.upsert_preset("P", {KEY: extras})
        calls = []
        previous = h.bind_demo

        @wraps(previous)
        def foreign(*args, **kwargs):
            calls.append("foreign")
            return previous(*args, **kwargs)

        h.bind_demo = foreign
        self.remove()
        cleanup = bridge.install(h, sys.modules["modules"].scripts, self.gr)
        self.addCleanup(cleanup)
        self.remove()  # A stale cleanup must not remove the new installation.
        self.bind()
        h.upsert_preset("Other", {"width": 1024})
        self.assertEqual(h.get_preset("P").get(KEY), extras)
        self.assertEqual(calls, ["foreign"])
        self.assertEqual(len(h.editor.form_fields), original_count + 1)
        self.assertFalse(self.warnings)
        cleanup()
        self.assertIs(h.bind_demo, foreign)

    def test_both_capture_paths_keep_detector_passes_beyond_max_tabs(self):
        h, e = self.host, self.host.editor
        face = {"ad_model": "face.pt", "ad_prompt": "new"}
        detector = NS(components={"enabled": self.widget()},
                      capture=lambda values: {"enabled": True, "tabs": [face]})
        with patch.object(bridge.adetailer, "discover", side_effect=[detector, None]):
            self.bind()
        for quick, enabled in ((True, True), (False, False)):
            with self.subTest(quick=quick, enabled=enabled):
                hand = {"ad_model": "hand.pt", "ad_prompt": "keep", "ad_tab_enable": enabled}
                prev = {"enabled": True, "tabs": [dict(face, ad_prompt="old"), hand]}
                data = {"version": 1, "tabs": {"txt2img": {"adetailer": prev}}}
                h.upsert_preset("P", {KEY: data})
                if quick:
                    self.quick_save()
                else:
                    selected = e.select.event.run("P")
                    draft = self.capture("txt2img", selected[-3], extra={detector.components["enabled"]: True})
                    values = h._field_values(draft[:len(e.form_fields)])
                    e.save_btn.event.run("P", selected[-1], "", *values)
                restored = h.get_preset("P")[KEY]["tabs"]["txt2img"]["adetailer"]
                self.assertEqual(restored["tabs"], [face, hand])

    def test_native_apply_and_quick_capture(self):
        self.bind()
        h, q = self.host, self.host.quickbar
        event = q.save_btn.event
        values = {v: 832 for tab in h.tabs.values() for k, v in tab.items() if k == "width"}
        for runner in self.runners.values():
            values[runner.inputs[0]] = 1
            fields = runner.script("X/Y/Z plot").infotext_fields
            values.update({comp: v for (comp, _), v in zip(fields, [1, "1216x832,", 0, 0], strict=True)})
        for tab in ("txt2img", "img2img", "video"):
            output = event.run("P", "", tab, *[values[c] for c in event.inputs[3:]])
            self.assertNotIn("X/Y/Z plot", [x.get("value") for x in output if isinstance(x, dict)])
        self.assertEqual(len(h.get_preset("P")[KEY]["tabs"]), 2)
        inline = q.inline_select.event.run("P")
        q.inline_save_btn.event.run("P", inline[-1], "Clone", *h._field_values(inline[1:-2]))
        self.assertEqual(h.get_preset("P")[KEY], h.get_preset("Clone")[KEY])
        h.upsert_preset("Only", {KEY: h.get_preset("P")[KEY], "target_tabs": ["txt2img"]})
        events = [f for f in self.demo.fns.values() if getattr(f.fn, "__name__", "") == "run_step3"]
        self.assertGreaterEqual(len(events), 3)
        for f in events:
            mapped = dict(zip(f.outputs, f.run("Only"), strict=True))
            self.assertEqual(mapped[self.runners["txt2img"].inputs[0]]["value"], "X/Y/Z plot")
            self.assertNotIn("value", mapped[self.runners["img2img"].inputs[0]])

    def test_size_text_precedes_the_axis_change_that_reads_it(self):
        self.bind()
        events = [f for f in self.demo.fns.values() if getattr(f.fn, "__name__", "") == "run_step3"]
        self.assertTrue(events)
        for event in events:
            for runner in self.runners.values():
                fields = runner.script("X/Y/Z plot").infotext_fields
                axis, text = fields[0][0], fields[1][0]
                self.assertLess(event.outputs.index(text), event.outputs.index(axis))
                self.assertLess(event.outputs.index(text), event.outputs.index(runner.inputs[0]))

    def test_incompatible_shape_does_not_half_patch(self):
        e = self.host.editor
        fields = list(e.form_fields)
        e.clear_btn.event.outputs = []
        self.bind()
        self.assertEqual(e.form_fields, fields)
        self.assertEqual(list(self.host.tabs["txt2img"]), ["width"])
        self.assertTrue(self.warnings)
        e.select.event.run("None")

    def test_unload_is_idempotent_and_respects_other_wrappers(self):
        self.bind()
        self.assertIsNot(self.host.normalize_preset, self.original)
        foreign = self.host.capture_from_ui = lambda: None
        self.remove()
        self.remove()
        self.assertIs(self.host.normalize_preset, self.original)
        self.assertIs(self.host.capture_from_ui, foreign)
