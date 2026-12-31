"""Exercise the native reForge controls on an isolated, model-free CI server."""

import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ORIGIN = "http://127.0.0.1:17862"
XYZ = "#script_txt2img_xyz_plot_"
AD = "#script_txt2img_adetailer_"
SCRIPT = "#txt2img_script_container #script_list"
SIZES = "1216x832,832x1216"
BASE = ("fixture base", "fixture base negative")
PASSES = (
    ("1st", "", "fixture, first pass", "fixture first negative"),
    ("2nd", "_2nd", "fixture, second pass", "fixture second negative"),
)


def preset(name):
    return json.loads(Path("presets.json").read_text())["presets"][name]["preset_extras"]


def dropdown(page, selector, value):
    field = page.locator(selector + ' input[role="combobox"]')
    field.click()
    page.get_by_role("option", name=value, exact=True).click()
    expect(field).to_have_value(value)


def tab(page, name):
    page.get_by_role("tab", name=name, exact=True).click()


def session(browser):
    context = browser.new_context(viewport={"width": 1920, "height": 1080})
    context.route("**/*", lambda route: route.continue_()
                  if urlsplit(route.request.url)[:2] == urlsplit(ORIGIN)[:2] else route.abort())
    page = context.new_page()
    page.set_default_timeout(30000)
    page.on("pageerror", lambda error: print("Browser error:", error))
    page.goto(ORIGIN, wait_until="domcontentloaded")
    tab(page, re.compile("^txt2(media|img)$", re.I))
    page.wait_for_function("window.opts != null")
    return page


def capture(page):
    tab(page, "Presets")
    page.locator("#presets_editor_capture_t2i").click()
    expect(page.locator("#presets_editor_status")).to_contain_text("Captured settings")


def save(page, name):
    page.locator("#presets_editor_name").get_by_role("textbox").fill(name)
    page.locator("#presets_editor_save").click()
    expect(page.locator("#presets_editor_status")).to_contain_text(f"Saved preset '{name}'")


def check_plot(page, expected=SIZES):
    expect(page.locator(SCRIPT + " input[role=combobox]")).to_have_value("X/Y/Z plot")
    expect(page.locator(XYZ + "x_type input[role=combobox]")).to_have_value("Size")
    expect(page.locator(XYZ + "x_values textarea")).to_be_visible()
    expect(page.locator(XYZ + "x_values textarea")).to_have_value(expected)


def edit_detectors(page, *, clear=False):
    panel = page.locator(AD + "ad_main_accordion")
    for label, suffix, prompt, negative in PASSES:
        tab(panel, label)
        enabled = page.locator(AD + "ad_tab_enable" + suffix).get_by_role("checkbox")
        enabled.check()
        dropdown(page, AD + "ad_model" + suffix, "None" if clear else "fixture.pt")
        page.locator(AD + "ad_prompt" + suffix + " textarea").fill("different" if clear else prompt)
        page.locator(AD + "ad_negative_prompt" + suffix + " textarea").fill("edited" if clear else negative)
        if clear:
            enabled.uncheck()
    tab(panel, "1st")


def check_detectors(page):
    for label, suffix, prompt, negative in PASSES:
        tab(page.locator(AD + "ad_main_accordion"), label)
        expect(page.locator(AD + "ad_tab_enable" + suffix).get_by_role("checkbox")).to_be_checked()
        expect(page.locator(AD + "ad_model" + suffix + " input[role=combobox]")).to_have_value("fixture.pt")
        for field, value in (("ad_prompt", prompt), ("ad_negative_prompt", negative)):
            textbox = page.locator(AD + field + suffix + " textarea")
            expect(textbox).to_be_visible()
            expect(textbox).to_have_value(value)


def check_detector_state(page):
    tab(page, "CI probe")
    page.locator("#read_ad_state").click()
    output = page.locator("#ad_state textarea")
    expect(output).not_to_have_value("")
    rows = json.loads(output.input_value())
    assert len(rows) == len(PASSES)
    for row, (_, _, prompt, negative) in zip(rows, PASSES):
        assert row["enabled"] and row["ui"] and row["model"] == "fixture.pt"
        assert row["prompts"] == [prompt, negative]
        assert row["resolved"] == [[prompt], [negative]]


def check_bindings(page):
    config = page.request.get(ORIGIN + "/config").json()
    for element in ("presets_editor_capture_t2i", "presets_editor_save", "reforge_preset_save"):
        ids = [c["id"] for c in config["components"] if c["props"].get("elem_id") == element]
        assert len(ids) == 1, (element, ids)
        calls = [d for d in config["dependencies"] if [ids[0], "click"] in d["targets"]
                 and d["backend_fn"]]
        assert len(calls) == 1, (element, len(calls))


def exercise(browser):
    a, b = session(browser), session(browser)
    check_bindings(a)
    a.locator("#txt2img_prompt textarea").fill(BASE[0])
    a.locator("#txt2img_neg_prompt textarea").fill(BASE[1])
    enabled = a.locator(AD + "ad_main_accordion-visible-checkbox")
    # In reForge the visible checkbox can enable a pass without expanding its panel.
    enabled.check()
    header = a.locator(AD + "ad_main_accordion > .label-wrap")
    if "open" not in header.get_attribute("class").split():
        header.click()
    expect(enabled).to_be_checked()
    edit_detectors(a)
    dropdown(a, SCRIPT, "X/Y/Z plot")
    dropdown(a, XYZ + "x_type", "Sampler")
    expect(a.locator(XYZ + "x_values textarea")).not_to_be_visible()
    dropdown(a, XYZ + "x_type", "Size")
    a.locator(XYZ + "x_values textarea").fill(SIZES)
    capture(a)
    capture(b)  # A's still-unsaved draft must survive a second session's capture.
    save(a, "Portrait")
    save(b, "Blank")
    full = preset("Portrait")
    data = full["tabs"]["txt2img"]
    assert full["version"] == 1 and data["xyz"] == {"enabled": True, "x_values": SIZES}
    assert data["adetailer"]["enabled"]
    for i, (_, _, prompt, negative) in enumerate(PASSES):
        saved = data["adetailer"]["tabs"][i]
        assert saved["ad_tab_enable"] and saved["ad_model"] == "fixture.pt"
        assert (saved["ad_prompt"], saved["ad_negative_prompt"]) == (prompt, negative)
    assert not preset("Blank")["tabs"]["txt2img"]["adetailer"]["enabled"]
    save(a, "Manager copy")
    assert preset("Manager copy") == full
    print("PASS manager capture, session isolation, save and save as")

    tab(a, re.compile("^txt2(media|img)$", re.I))
    edit_detectors(a, clear=True)
    enabled.uncheck()
    dropdown(a, XYZ + "x_type", "Sampler")
    expect(a.locator(XYZ + "x_values textarea")).not_to_be_visible()
    dropdown(a, SCRIPT, "None")
    a.locator("#reforge_preset_edit_btn").click()
    a.locator("#reforge_preset_save_name").get_by_role("textbox").fill("Disabled")
    a.locator("#reforge_preset_save").click()
    expect(a.locator("#reforge_preset_status")).to_contain_text("Saved 'Disabled'")
    off = preset("Disabled")["tabs"]["txt2img"]
    assert not off["adetailer"]["enabled"] and not off["xyz"]["enabled"]
    edited = off["adetailer"]["tabs"][1]
    assert not edited["ad_tab_enable"] and edited["ad_model"] == "None"
    assert (edited["ad_prompt"], edited["ad_negative_prompt"]) == ("different", "edited")
    a.locator("#reforge_preset_inline_close").click()
    dropdown(a, "#reforge_preset_select", "Portrait")
    check_plot(a)
    expect(enabled).to_be_checked()
    expect(a.locator("#txt2img_prompt textarea")).to_have_value(BASE[0])
    expect(a.locator("#txt2img_neg_prompt textarea")).to_have_value(BASE[1])
    # Read native State before interacting with either ADetailer tab.
    check_detector_state(a)
    tab(a, re.compile("^txt2(media|img)$", re.I))
    if "open" not in header.get_attribute("class").split():
        header.click()
    check_detectors(a)
    print("PASS quick save, quick apply, XYZ and both ADetailer prompt pairs in UI, State and get_prompt")

    a.locator("#reforge_preset_edit_btn").click()
    name = a.locator("#reforge_preset_inline_name").get_by_role("textbox")
    expect(name).to_have_value("Portrait")
    name.fill("Inline copy")
    a.locator("#reforge_preset_inline_save").click()
    expect(a.locator("#reforge_preset_status")).to_contain_text("Saved 'Inline copy'")
    assert preset("Inline copy") == full
    a.locator("#reforge_preset_inline_close").click()
    tab(a, "Presets")
    dropdown(a, "#presets_editor_select", "Disabled")
    a.locator("#presets_editor_apply").click()
    expect(a.locator("#presets_editor_status")).to_contain_text("Applied 'Disabled'")
    tab(a, re.compile("^txt2(media|img)$", re.I))
    expect(enabled).not_to_be_checked()
    expect(a.locator(SCRIPT + " input[role=combobox]")).to_have_value("None")
    print("PASS inline save as, manager apply and explicit off")

    dropdown(a, "#reforge_preset_select", "Portrait")
    check_plot(a)
    a.locator(XYZ + "x_values textarea").fill("1216x832,")
    capture(a)
    save(a, "Comma")
    tab(a, "Settings")
    with a.expect_navigation(wait_until="domcontentloaded", timeout=120000):
        a.locator("#settings_restart_gradio").click()
    a.wait_for_function("window.opts != null")
    tab(a, re.compile("^txt2(media|img)$", re.I))
    check_bindings(a)
    dropdown(a, "#reforge_preset_select", "Comma")
    check_plot(a, "1216x832,")
    expect(enabled).to_be_checked()
    check_detector_state(a)
    print("PASS native UI reload, single bindings, exact trailing comma and restored state")


def without_adetailer(browser):
    page = session(browser)
    expect(page.locator(AD + "ad_main_accordion")).to_have_count(0)
    full = preset("Portrait")
    dropdown(page, "#reforge_preset_select", "Portrait")
    check_plot(page)
    tab(page, "Presets")
    dropdown(page, "#presets_editor_select", "Portrait")
    page.get_by_text("Preset JSON", exact=True).click()
    expect(page.locator("#presets_editor_json textarea")).to_have_value(re.compile("fixture.pt"))
    capture(page)
    save(page, "Recovered")
    assert preset("Recovered") == full
    print("PASS restart, restore and recapture without ADetailer")


if __name__ == "__main__":
    if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted" or Path.cwd() != Path(os.environ["REFORGE_ROOT"]):
        raise SystemExit("CI only")
    expect.set_options(timeout=30000)
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome" if shutil.which("google-chrome") else None)
        (exercise if os.environ["MODE"] == "full" else without_adetailer)(chrome)
        chrome.close()
