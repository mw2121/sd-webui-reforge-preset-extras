"""Separate CI-only extension reading the same gr.State supplied to generation."""

import json
import os
from types import SimpleNamespace

import gradio as gr
from modules import script_callbacks, scripts
from modules_forge import user_presets


def probe():
    detector = scripts.scripts_txt2img.script("ADetailer")
    if detector is None:
        return []

    def read(first, second, prompt, negative):
        # Exercise ADetailer's normal argument validation and prompt fallback without inference.
        parent = SimpleNamespace(
            iteration=0, batch_size=1, batch_index=0,
            prompt=prompt, negative_prompt=negative,
            all_prompts=[prompt], all_negative_prompts=[negative],
        )
        args = detector.get_args(parent, first, second)
        return json.dumps([
            {
                "model": state["ad_model"],
                "enabled": state["ad_tab_enable"],
                "ui": state["is_api"] == (),
                "prompts": [state["ad_prompt"], state["ad_negative_prompt"]],
                "resolved": detector.get_prompt(parent, arg),
            }
            for state, arg in zip((first, second), args, strict=True)
        ])

    with gr.Blocks() as interface:
        button = gr.Button("Read state", elem_id="read_ad_state")
        output = gr.Textbox(interactive=False, elem_id="ad_state")
        base = user_presets.tabs["txt2img"]
        inputs = [detector.controls[2], detector.controls[3], base["prompt"], base["negative_prompt"]]
        button.click(fn=read, inputs=inputs, outputs=[output])
    return [(interface, "CI probe", "ci_probe")]


if os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
    script_callbacks.on_ui_tabs(probe)
