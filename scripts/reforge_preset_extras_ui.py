"""Loaded by reForge's extension loader. No inference hooks or model dependencies."""

import gradio as gr
from modules import script_callbacks, scripts
from modules_forge import user_presets

from reforge_preset_extras.bridge import install

script_callbacks.on_script_unloaded(install(user_presets, scripts, gr))
