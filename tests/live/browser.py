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
PROMPT = "fixture, first pass"


def preset(name):
    return json.loads(Path("presets.json").read_text())["presets"][name]["preset_extras"]


def dropdown(page, selector, value):
    field = page.locator(selector + ' input[role="combobox"]')
    field.click()
    page.get_by_role("option", name=re.compile(r"^(?:✓\s*)?" + re.escape(value) + "$")).click()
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
    page.locator("#presets_editor_name textarea").fill(name)
    page.locator("#presets_editor_save").click()
    expect(page.locator("#presets_editor_status")).to_contain_text(f"Saved preset '{name}'")


def check_plot(page):
    expect(page.locator(SCRIPT + " input[role=combobox]")).to_have_value("X/Y/Z plot")
    expect(page.locator(XYZ + "x_type input[role=combobox]")).to_have_value("Size")
    expect(page.locator(XYZ + "x_values textarea")).to_be_visible()
    expect(page.locator(XYZ + "x_values textarea")).to_have_value(SIZES)


def exercise(browser):
    a, b = session(browser), session(browser)
    enabled = a.locator(AD + "ad_main_accordion-visible-checkbox")
    enabled.check()
    dropdown(a, AD + "ad_model", "fixture.pt")
    a.locator(AD + "ad_prompt textarea").fill(PROMPT)
    dropdown(a, SCRIPT, "X/Y/Z plot")
    dropdown(a, XYZ + "x_type", "Size")
    a.locator(XYZ + "x_values textarea").fill(SIZES)
    capture(a)
    capture(b)  # A's still-unsaved draft must survive a second session's capture.
    save(a, "Portrait")
    save(b, "Blank")
    full = preset("Portrait")
    data = full["tabs"]["txt2img"]
    assert full["version"] == 1 and data["xyz"] == {"enabled": True, "x_values": SIZES}
    assert data["adetailer"]["enabled"] and data["adetailer"]["tabs"][0]["ad_prompt"] == PROMPT
    assert not preset("Blank")["tabs"]["txt2img"]["adetailer"]["enabled"]
    save(a, "Manager copy")
    assert preset("Manager copy") == full
    print("PASS manager capture, session isolation, save and save as")

    tab(a, re.compile("^txt2(media|img)$", re.I))
    a.locator(AD + "ad_prompt textarea").fill("different")
    dropdown(a, AD + "ad_model", "None")
    enabled.uncheck()
    dropdown(a, XYZ + "x_type", "Seed")
    a.locator(XYZ + "x_values textarea").fill("42")
    dropdown(a, SCRIPT, "None")
    a.locator("#reforge_preset_edit_btn").click()
    a.locator("#reforge_preset_save_name textarea").fill("Disabled")
    a.locator("#reforge_preset_save").click()
    expect(a.locator("#reforge_preset_status")).to_contain_text("Saved 'Disabled'")
    off = preset("Disabled")["tabs"]["txt2img"]
    assert not off["adetailer"]["enabled"] and not off["xyz"]["enabled"]
    a.locator("#reforge_preset_inline_close").click()
    dropdown(a, "#reforge_preset_select", "Portrait")
    check_plot(a)
    expect(enabled).to_be_checked()
    expect(a.locator(AD + "ad_prompt textarea")).to_have_value(PROMPT)
    expect(a.locator(AD + "ad_model input[role=combobox]")).to_have_value("fixture.pt")
    tab(a, "CI probe")
    a.locator("#read_ad_state").click()
    expect(a.locator("#ad_state textarea")).to_have_value(f"fixture.pt|{PROMPT}|True")
    print("PASS quick save, quick apply, XYZ and ADetailer session state")

    a.locator("#reforge_preset_edit_btn").click()
    name = a.locator("#reforge_preset_inline_name textarea")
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


def without_adetailer(browser):
    page = session(browser)
    expect(page.locator(AD + "ad_main_accordion")).to_have_count(0)
    full = preset("Portrait")
    dropdown(page, "#reforge_preset_select", "Portrait")
    check_plot(page)
    tab(page, "Presets")
    dropdown(page, "#presets_editor_select", "Portrait")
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
