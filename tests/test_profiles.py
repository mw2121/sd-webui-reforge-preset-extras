import unittest

from reforge_preset_extras.profiles import KEY, MISSING, combine, eligible, preserve


class Profiles(unittest.TestCase):
    def test_native_and_opaque_round_trip(self):
        self.assertEqual(preserve({"unknown": "x"}, {"width": 20}), {"width": 20})
        data = {KEY: {"version": 8, "future": [1]}}
        result = preserve(data, {"width": 20})
        self.assertEqual(result, {"width": 20, **data})
        result[KEY]["future"].append(2)
        self.assertEqual(data[KEY]["future"], [1])
        self.assertEqual(preserve({KEY: None}, {}), {KEY: None})

    def test_recapture_keeps_unavailable_features_and_separate_tabs(self):
        first = combine(MISSING, "img2img", {"adetailer": {"enabled": True}})
        both = combine(first, "txt2img", {"xyz": {"enabled": True}, "future": [3]})
        again = combine(both, "txt2img", {"xyz": {"enabled": False}})
        self.assertEqual(again["version"], 1)
        self.assertEqual(again["tabs"]["img2img"], first["tabs"]["img2img"])
        self.assertEqual(again["tabs"]["txt2img"], {"xyz": {"enabled": False}, "future": [3]})
        self.assertTrue(both["tabs"]["txt2img"]["xyz"]["enabled"])
        self.assertEqual(combine(again, "video", {}), again)
        self.assertEqual(combine(again, "audio", {}), again)
        self.assertIs(combine(MISSING, "txt2img", {}), MISSING)
        replaced = combine(again, "txt2img", {"xyz": None})
        self.assertEqual(replaced["tabs"]["txt2img"], {"future": [3]})
        self.assertEqual(replaced["tabs"]["img2img"], first["tabs"]["img2img"])

    def test_invalid_and_newer_data_cannot_be_overwritten(self):
        for raw in (None, [], "bad", {"version": True, "tabs": {}}, {"version": 2, "tabs": {}},
                    {"version": 1, "tabs": []}, {"version": 1, "tabs": {"txt2img": []}}):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    combine(raw, "txt2img", {"xyz": {}})
                self.assertEqual(combine(raw, "video", {}), raw)
                with self.assertRaises(ValueError):
                    eligible({KEY: raw}, None)

    def test_eligible_even_without_native_updates(self):
        data = {KEY: combine(MISSING, "txt2img", {"xyz": {"enabled": False}})}
        self.assertEqual(eligible({}, None), {})
        self.assertEqual(eligible(data, "img2img"), {})
        self.assertEqual(eligible(data, "txt2img"), data[KEY]["tabs"])
        self.assertEqual(eligible(dict(data, target_tabs=[]), None), {})
        self.assertEqual(eligible(dict(data, target_tabs=["img2img"]), None), {})
        self.assertEqual(eligible(dict(data, target_tabs=["txt2img"]), None), data[KEY]["tabs"])
