"""Separate CI-only extension reading the same gr.State supplied to generation."""

import os

import gradio as gr
from modules import script_callbacks, scripts


def probe():
    detector = scripts.scripts_txt2img.script("ADetailer")
    if detector is None:
        return []

    def read(state):
        return f"{state['ad_model']}|{state['ad_prompt']}|{state['is_api'] == ()}"

    with gr.Blocks() as interface:
        button = gr.Button("Read state", elem_id="read_ad_state")
        output = gr.Textbox(interactive=False, elem_id="ad_state")
        button.click(fn=read, inputs=[detector.controls[2]], outputs=[output])
    return [(interface, "CI probe", "ci_probe")]


if os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted":
    script_callbacks.on_ui_tabs(probe)
