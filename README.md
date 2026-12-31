# Preset Extras for reForge

Select a reForge preset to load your checkpoint, generation settings, ADetailer passes and X/Y/Z Size plot together. Use the existing **Presets** tab and the preset selector at the top of the WebUI. Your prompts stay available for the picture you want to make.

## Install

1. Back up `presets.json` in the active reForge data directory if it already exists. If you use Stability Matrix, choose the package you want to test and check whether its launch arguments set `--data-dir`.
2. To use face or hand passes, install [ADetailer-reForge](https://github.com/Panchovix/ADetailer-reForge/tree/reforge) and make sure your detectors appear in its dropdown. You can use the built-in Size plot without ADetailer.
3. In reForge, open **Extensions → Install from URL**. Paste the URL below and click **Install**.
4. Stop and restart the WebUI process. In Stability Matrix, use **Stop**, then **Launch** for that package.

```text
https://github.com/mw2121/sd-webui-reforge-preset-extras.git
```

Preset Extras adds no Python dependencies and needs no API flag. It works independently of Agent Scheduler. There is no additional top-level tab.

## Save your first model profile

1. In **txt2media** (txt2img), set the checkpoint, steps, sampler, CFG and base size. For a portrait plus landscape example, start at 832 × 1216.
2. Enable ADetailer and choose a detector on each pass you want to use. Set the prompts and denoising strength. Switch off unused passes.
3. Select **Script → X/Y/Z plot**. Set **X type** to **Size**, and both **Y type** and **Z type** to **Nothing**. Enter the line below in **X values**.

   ```text
   1216x832,832x1216
   ```

4. Open **Presets**, include txt2media in the target tabs and click **Capture from txt2img**. Review the values, enter a new **Preset Name** such as `SDXL both orientations`, then click **New**. Capture changes the draft only. Use **Save** to update a selected preset.
5. Change the detector or choose **Script → None**. Select your saved preset in the top bar, or select it in **Presets** and click **Apply to UI**. Check that both the detector and Size list return before generating.

For a second profile that uses only the base resolution, choose **Script → None**, disable ADetailer if desired, and capture again under a different name. To update from the active generation tab without opening the full editor, use the preset gear and **Save from tab**. This writes immediately.

**Copy custom prompt prefixes before recapturing.** reForge does not capture regular generation prompts as prefixes. **Save from tab** can erase a preset's existing prefixes. To keep them, use the full editor, capture the settings, then paste the positive and negative prefixes back into **Prompt prefixes** before saving. ADetailer prompts are captured separately.

## What gets saved

| Feature | Behavior |
| --- | --- |
| ADetailer | Main toggle, Skip img2img and per-pass controls, including detector, prompts, masks, inpainting, sampling overrides and available ControlNet settings. Detector files stay on your computer. |
| X/Y/Z plot | Script selection and the exact X Size text with Y and Z set to Nothing. Other plot options, such as legend, grid and seed variation, stay as they are. |
| Other scripts | Capturing another selectable script clears a previously stored Size selection for that tab without storing the other script. An unsupported active X/Y/Z layout raises a capture error. |
| Generation tabs | txt2img and img2img keep separate extras. Capture each tab you want to restore and include it in the preset targets. The native editor still shares core settings such as width. |
| Older presets | A preset without extra fields leaves the current script and detector controls alone. To turn them off explicitly, capture a preset with Script set to None and ADetailer disabled. |

The extension preserves a trailing comma such as `1216x832,` exactly. reForge treats that as a second empty size and falls back to the base dimensions. Listing both sizes explicitly avoids an invalid-size warning.

## Troubleshooting and removal

- **No extra settings appear.** Use **Capture from txt2img** or **Save from tab** first. Look for `preset_extras` in **Stored preset JSON**. Confirm that your generation tab is targeted and both extensions are enabled. Check the launch console for compatibility warnings.
- **A detector is missing.** If ADetailer is absent, its saved settings remain in the preset. If an enabled detector or required override cannot be restored, check the warning, install or select a valid model, and recapture. Review the saved number of passes under **Settings → ADetailer → Max Tabs**.
- **Moving from a prompt-based workaround.** Remove any embedded generation-parameter line from the positive prefix and put the negative tags in the negative prefix. Check both fields after capture and before saving.
- **Updating or removing.** Back up `presets.json` first. Use **Extensions → Installed** to update or disable, then restart. **Saving any preset with Preset Extras disabled can strip the extra data from every preset** because stock reForge rewrites its file using recognized fields only. Restore a backup with the WebUI stopped and the extension re-enabled.

The file includes ADetailer prompts and model names in plain text. Review it before sharing.

## Compatibility and development

This extension targets [Panchovix reForge at 473d3e79](https://github.com/Panchovix/stable-diffusion-webui-reForge/commit/473d3e79fbbf9d167a917d8b7101a638896d716d) with Gradio 6.33.0 and [ADetailer-reForge at daf3923](https://github.com/Panchovix/ADetailer-reForge/commit/daf3923f28f46cc936c5f2c8e8dde06ff3914816). Other forks and ADetailer variants may expose different controls.

See the [developer guide](docs/DEVELOPMENT.md) for the JSON layout, host integration and tests. [GitHub Actions](https://github.com/mw2121/sd-webui-reforge-preset-extras/actions) runs the browser checks on an isolated CPU host. These checks exercise preset controls and session state without performing image generation.
