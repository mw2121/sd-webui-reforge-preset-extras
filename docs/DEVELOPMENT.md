# Developing Preset Extras

## Data path

The runtime entry point is `scripts/reforge_preset_extras_ui.py`. reForge adds the extension directory to its import path. The entry point installs a narrow set of runtime wrappers from `reforge_preset_extras/bridge.py` and registers their cleanup with `on_script_unloaded`. No files are copied into host modules.

1. **Build.** reForge resets its tab registry at the start of UI creation. The extension discovers rendered controls just before `user_presets.bind_demo` snapshots capture and apply lists. ADetailer clears its build-time widget registry at app start. Discovery has to happen between those two events.
2. **Capture.** The adapters read current widget inputs. ADetailer State can lag behind a slider change, so the two guidance controls take precedence over their cached pair. Script and axis indices are translated to labels. Widget identities stay in the current build.
3. **Edit.** Each editor has a server-side Gradio State field just before its preview or summary. The manager already wired Select and Clear during construction. The bridge checks both output layouts before inserting that field. Capture passes the previous draft via a scoped context variable and resets it even on failure. Native baselines still track the extra field for stale and dirty edits.
4. **Persist.** The manager commits the draft with Save or New. Quick Save records the first native lookup in a callback-scoped context variable, reads the destination strictly under the host write lock and supplies the initial snapshot for the host's conflict check. A missing destination is distinct from an empty preset. If the editor layout is incompatible, saves retain the existing destination's extension data. The host owns file replacement.
5. **Apply.** Project validated values only in the final control phase, when the host supplies current prompts. Quick Save’s cross-tab synchronization and model selection skip this step. A script-only preset can target a tab even if reForge returns no native update for it. Gradio 6.33 accepts value updates on State. The ADetailer adapter also restores the per-pass dictionary used at generation time.
6. **Unload.** The host holds an installation token independent of function metadata. Cleanup restores functions that we still own and leaves any hooks retained by other wrappers as pass-throughs. A full UI reload constructs fresh widgets. Use a full restart after editing Python.

ADetailer stores passes by index. When Max Tabs shrinks, recapture updates the visible prefix and retains the unseen suffix. During apply, a missing enabled pass with a detector requires attention. Disabled passes and inactive overrides do not require installed models. Use ADetailer's own module classifier for VAE precedence.

Keep the X values textbox ahead of X type and Script in the registered controls. Gradio can dispatch the axis change while it processes the other outputs. The native axis handler echoes the textbox value, so emitting the type first can replace a saved Size list with old or blank text. The browser test exercises this by switching from Sampler to None before applying Size.

## JSON contract

An example inside a single preset entry follows. The visible generation defaults stay in native keys. The extension only claims `preset_extras`.

```json
{
  "width": 832,
  "height": 1216,
  "target_tabs": ["txt2img"],
  "preset_extras": {
    "version": 1,
    "tabs": {
      "txt2img": {
        "xyz": {"enabled": true, "x_values": "1216x832,832x1216"}
      },
      "img2img": {
        "xyz": {"enabled": false}
      }
    }
  }
}
```

The example stores both tabs but applies only txt2img. Omitting an integration leaves its controls alone. Explicit off selects None or disables ADetailer. When editing by hand, stop the host first and keep a backup. Start from a captured profile.

`adetailer` contains `enabled`, `skip_img2img` and a `tabs` array. Each element stores the complete native widget set named by `lib_adetailer.ui.ALL_ARGS.attrs`. Example paths include `tabs[0].ad_model`, `tabs[0].ad_prompt` and `tabs[0].ad_denoising_strength`. Guidance uses a two-number array for either slider UI. The adapter rebuilds the internal UI marker on restore. Never serialize live components, session objects or host update instructions.

New format versions require explicit migration tests. Unknown envelope versions must survive unrelated saves. Capture should reject incompatible data instead of replacing it. Keep any fixtures synthetic and small.

## Test loop

Use a fresh checkout of the extension. Python 3.12 matches CI. The isolated adapter tests only need the standard library.

```sh
python -B -m unittest discover -s tests -v
```

To include host contracts, fetch reForge into an unused scratch directory outside the extension tree. For example, from the extension root in PowerShell run the following commands.

```powershell
$env:REFORGE_ROOT = Join-Path ([System.IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
git init $env:REFORGE_ROOT
git -C $env:REFORGE_ROOT fetch --depth=1 https://github.com/Panchovix/stable-diffusion-webui-reForge.git 473d3e79fbbf9d167a917d8b7101a638896d716d
git -C $env:REFORGE_ROOT checkout --detach FETCH_HEAD
python -B -m unittest discover -s tests -v
```

`tests/test_host.py` executes upstream Python from the supplied checkout. Use only trusted source. Lightweight stand-ins supply Gradio and shared options. Temporary preset files live in an isolated test directory. Check that the native tests ran instead of being skipped.

For browser testing use **Actions → Test preset extras → Run workflow** on the branch to verify. The workflow also runs on pull requests and pushes to `main` and `feature/preset-extras`. Its runner builds a disposable virtual environment, installs the pinned host and detector extension, uses an empty detector fixture and launches a loopback-only CPU WebUI. The CI probe reads the Gradio State passed to ADetailer for both passes. It is a separate test fixture and is never registered by the installed extension. No rendering or detector inference is required.

## When updating upstream pins

- Compare `modules_forge/user_presets.py` and `extensions-builtin/reforge_presets_editor/scripts/presets_editor.py` with the previous revision. Inspect draft ordering, select/clear outputs, quick-save inputs, application phases and normalization.
- Check `modules/scripts.py`, `scripts/xyz_grid.py` and the ADetailer files `lib_adetailer/ui.py`, `lib_adetailer/args.py` and `scripts/adetailer.py`. Verify native titles, dropdown preprocessing, control identity, guidance widgets and registry cleanup.
- Update the pinned revisions in the workflow runner, local setup and README together. Test old profiles, explicit off, different tab counts and missing detectors. Review the complete diff, including tests, before promotion.
- If a regression appears, reproduce on a fresh profile and compare its stored JSON, visible controls and server State. Keep the old backup. Revert the affected feature and matching tests together if necessary.
