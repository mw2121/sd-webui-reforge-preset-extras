"""Translate native Gradio preset events without replacing reForge's save or apply logic."""

from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from functools import wraps

from . import adetailer, xyz
from .profiles import KEY, MISSING, combine, eligible, preserve


class _Capture(dict):
    """A Quick Save must merge against the destination under the host write lock."""


def _patch(stack, namespace, key, replacement):
    original = namespace[key]

    @wraps(original)
    def dispatch(*args, **kwargs):
        return replacement(*args, **kwargs)

    namespace[key] = dispatch

    def restore():
        # A later extension may still call dispatch through its own wrapper.
        nonlocal replacement
        replacement = original
        if namespace.get(key) is dispatch:
            namespace[key] = original

    stack.callback(restore)


def _form_hooks(stack, namespace, render_name, parse_name):
    """Both editors exclude their final preview from the baseline and save inputs."""
    render = namespace[render_name]
    parse = namespace[parse_name]

    @wraps(render)
    def render_with_draft(preset, *args, **kwargs):
        values = render(preset, *args, **kwargs)
        # Never expose an opaque future envelope as a top-level Gradio update.
        values.insert(-1, preserve(preset, {}))
        return values

    @wraps(parse)
    def parse_with_draft(*values, **kwargs):
        result = parse(*values[:-1], **kwargs)
        return preserve(values[-1], result)

    _patch(stack, namespace, render_name, render_with_draft)
    _patch(stack, namespace, parse_name, parse_with_draft)


def _manager_events(editor, demo):
    """Select and Clear are the only full-form events registered before bind_demo."""
    fields = [*editor.form_fields, editor.json_preview]
    matches = []
    for last in (editor.baseline, editor.status):
        events = [event for event in demo.fns.values() if event.outputs == [*fields, last]]
        if len(events) != 1:
            raise ValueError("Unexpected Presets editor event layout")
        matches.append(events[0])
    return matches


@contextmanager
def _capture_inputs(editor, draft, prior):
    """Supply the old session draft separately from the host's strict zip of controls."""
    def binder(click):
        def register(*, fn, inputs, **options):
            def with_prior(*args):
                token = prior.set(args[-1] or {})
                try:
                    return fn(*args[:-1])
                finally:
                    prior.reset(token)
            return click(fn=with_prior, inputs=[*inputs, draft], **options)
        return register

    with ExitStack() as cleanup:
        for button in (editor.capture_t2i_btn, editor.capture_i2i_btn,
                       editor.capture_vid_btn, editor.capture_aud_btn):
            cleanup.callback(setattr, button, "click", button.click)
            button.click = binder(button.click)
        yield


@contextmanager
def _track_quick_save(button, snapshot):
    """Remember the lookup that supplies the host's inherited fields for this click."""
    click = button.click

    def register(*, fn, **options):
        @wraps(fn)
        def run(*args):
            token = snapshot.set([])
            try:
                return fn(*args)
            finally:
                snapshot.reset(token)
        return click(fn=run, **options)

    button.click = register
    try:
        yield
    finally:
        button.click = click


def _discover(host, scripts, demo, gr):
    bindings = {}
    for tab in ("txt2img", "img2img"):
        if not host.tabs.get(tab):
            continue
        runner = getattr(scripts, "scripts_" + tab)
        for name, module in (("adetailer", adetailer), ("xyz", xyz)):
            try:
                adapter = module.discover(runner)
                if adapter is None:
                    continue
                if not all(host._in_demo(demo, c) for c in adapter.components.values()):
                    raise ValueError("Missing rendered controls")
            except (AttributeError, TypeError, ValueError) as exc:
                gr.Warning(f"Preset Extras skipped {tab} {name}: {exc}")
                continue
            bindings.setdefault(tab, {})[name] = adapter
    return bindings


def _field(tab, name, key):
    return f"{KEY}.{tab}.{name}.{key}"


def _merge(result, previous, tab, patch):
    data = combine(previous.get(KEY, MISSING), tab, patch)
    if data is not MISSING:
        result[KEY] = data
    return result


def install(host, scripts, gr):
    """Install once per script load. The returned cleanup only removes owned hooks."""
    if getattr(host, "_preset_extras_installation", None) is not None:
        return lambda: None

    lifetime = ExitStack()
    owner = object()

    def release():
        if getattr(host, "_preset_extras_installation", None) is owner:
            del host._preset_extras_installation

    lifetime.callback(release)
    build = ExitStack()
    lifetime.callback(build.close)
    prior = ContextVar("manager_draft", default=None)
    snapshot = ContextVar("quick_save_snapshot", default=None)
    adapters = {}
    inactive = False
    get_preset = host.get_preset
    normalize = host.normalize_preset
    capture = host.capture_from_ui
    apply = host.apply_preset
    upsert = host.upsert_preset
    bind = host.bind_demo

    @wraps(normalize)
    def normalized(payload):
        return preserve(payload, normalize(payload))

    @wraps(capture)
    def captured(values=None, **kwargs):
        result = capture(values, **kwargs)
        patch = {}
        tab = None
        try:
            for candidate, integrations in adapters.items():
                for name, adapter in integrations.items():
                    fields = {k: _field(candidate, name, k) for k in adapter.components}
                    if not any(key in (values or {}) for key in fields.values()):
                        continue
                    tab = candidate
                    patch[name] = adapter.capture({k: values.get(v) for k, v in fields.items()})
            if prior.get() is not None:
                return _merge(result, prior.get(), tab, patch)
        except ValueError as exc:
            raise gr.Error(str(exc)) from exc
        marked = _Capture(result)
        marked.tab, marked.patch = tab, patch
        return marked

    @wraps(get_preset)
    def lookup(name, data_dir=None):
        preset = get_preset(name, data_dir)
        reads = snapshot.get()
        if reads is not None and not reads:
            reads.append(preset)
        return preset

    @wraps(upsert)
    def saved(name, payload, data_dir=None, **kwargs):
        if not inactive and not isinstance(payload, _Capture):
            return upsert(name, payload, data_dir, **kwargs)
        with host._preset_write_lock:
            existing = host.load_presets(data_dir=data_dir, strict=True).get(name.strip())
            if inactive:
                # Native editor forms cannot represent extras on an unknown layout.
                merged = preserve(existing, dict(payload))
            else:
                try:
                    merged = _merge(dict(payload), existing or {}, payload.tab, payload.patch)
                except ValueError as exc:
                    raise RuntimeError(str(exc)) from exc
            reads = snapshot.get()
            kwargs.setdefault("expected", reads[0] if reads else existing)
            return upsert(name, merged, data_dir, **kwargs)

    @wraps(apply)
    def applied(name, current_tab=None, data_dir=None, apply_opts=True,
                save_config=False, current_prompts=None):
        result = apply(name, current_tab, data_dir, apply_opts, save_config, current_prompts)
        # Only wire_apply's final phase passes prompts. Ignore model and quick-save sync.
        if current_prompts is None or not result["applied"]:
            return result
        try:
            targets = eligible(result["preset"], current_tab)
        except ValueError as exc:
            gr.Warning(str(exc))
            return result
        for tab, data in targets.items():
            for feature, adapter in adapters.get(tab, {}).items():
                if feature not in data:
                    continue
                updates = adapter.restore(data[feature], gr.Warning)
                # Gradio 6.33 accepts gr.update(value=...) on State as well as widgets.
                result["tab_updates"].setdefault(tab, {}).update(
                    {_field(tab, feature, k): v for k, v in updates.items()}
                )
        return result

    @wraps(bind)
    def bind_controls(demo, settings, load_hooks=None):
        # Quick Save remains available even if the editor layout is incompatible.
        button = getattr(host.quickbar, "save_btn", None)
        with ExitStack() as registration:
            if host._in_demo(demo, button) and callable(getattr(button, "click", None)):
                registration.enter_context(_track_quick_save(button, snapshot))
            return bind_editors(demo, settings, load_hooks)

    def bind_editors(demo, settings, load_hooks):
        nonlocal inactive
        build.close()
        adapters.clear()
        inactive = True
        manager = host.editor
        quick = host.quickbar
        try:
            bindings = _discover(host, scripts, demo, gr)
            if manager is not None and host._in_demo(demo, manager.select):
                module = manager.bind_demo_events.__globals__
                events = _manager_events(manager, demo)
                if not all(callable(module.get(k)) for k in ("_dict_to_form", "_form_to_dict")):
                    raise ValueError("Unknown Presets editor format")
            else:
                manager = None
            if quick is not None and host._in_demo(demo, getattr(quick, "inline_group", None)):
                if not isinstance(quick.inline_fields, list) or not quick.inline_fields:
                    raise ValueError("Unexpected inline editor format")
            else:
                quick = None
        except (AttributeError, KeyError, ValueError, TypeError) as exc:
            gr.Warning(f"Preset Extras inactive: {exc}")
            return bind(demo, settings, load_hooks)

        inactive = False
        adapters.update(bindings)
        for tab, integrations in adapters.items():
            for name, adapter in integrations.items():
                for key, component in adapter.components.items():
                    host.tabs[tab][_field(tab, name, key)] = component
        with ExitStack() as during_bind:
            if manager is not None:
                draft = gr.State({})
                manager.form_fields.append(draft)
                for event in events:
                    event.outputs.insert(-2, draft)
                _form_hooks(build, module, "_dict_to_form", "_form_to_dict")
                during_bind.enter_context(_capture_inputs(manager, draft, prior))
            if quick is not None:
                quick.inline_fields.insert(-1, gr.State({}))
                _form_hooks(build, vars(host), "_inline_values_from_preset", "_inline_form_to_payload")
            return bind(demo, settings, load_hooks)

    host._preset_extras_installation = owner
    for key, wrapper in (("get_preset", lookup), ("normalize_preset", normalized), ("capture_from_ui", captured),
                         ("upsert_preset", saved), ("apply_preset", applied), ("bind_demo", bind_controls)):
        _patch(lifetime, vars(host), key, wrapper)
    return lifetime.close
