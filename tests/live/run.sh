#!/usr/bin/env bash
# Disposable GitHub runner only. Never reuse a WebUI, browser profile, or model.
set -euo pipefail
[[ "$GITHUB_ACTIONS" == true && "$RUNNER_ENVIRONMENT" == github-hosted ]]
lab="$(mktemp -d "$RUNNER_TEMP/preset-extras.XXXXXXXX")"
export REFORGE_ROOT="$lab/reforge"
export CUDA_VISIBLE_DEVICES="" GRADIO_ANALYTICS_ENABLED=False
export PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_PROGRESS_BAR=off

checkout() {
  git init -q "$1"
  git -C "$1" fetch -q --depth=1 "https://github.com/Panchovix/$2.git" "$3"
  git -C "$1" checkout -q --detach FETCH_HEAD
}

checkout "$REFORGE_ROOT" stable-diffusion-webui-reForge 473d3e79fbbf9d167a917d8b7101a638896d716d
ext="$REFORGE_ROOT/extensions/sd-webui-reforge-preset-extras"
ad="$REFORGE_ROOT/extensions/ADetailer-reForge"
checkout "$ad" ADetailer-reForge daf3923f28f46cc936c5f2c8e8dde06ff3914816
mkdir -p "$ext" "$REFORGE_ROOT/extensions/ci-probe/scripts" "$REFORGE_ROOT/models/adetailer"
git archive HEAD | tar -x -C "$ext"
cp tests/live/probe.py "$REFORGE_ROOT/extensions/ci-probe/scripts/state_probe.py"
touch "$REFORGE_ROOT/models/adetailer/fixture.pt"

python -m venv "$lab/env"
source "$lab/env/bin/activate"
python -m pip install -q --upgrade pip wheel 'setuptools>=77.0.3,<81'
python -m pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu
python -m pip install -q --no-build-isolation https://github.com/openai/CLIP/archive/d05afc436d78f1c48dc0dbf8e5980a9d471f35f6.zip
python -m pip install -q -r "$REFORGE_ROOT/requirements_versions.txt" \
  ultralytics==8.3.253 mediapipe==0.10.35 playwright
if ! command -v google-chrome >/dev/null; then python -m playwright install chromium; fi
python -B -m unittest discover -s tests -v

cd "$REFORGE_ROOT"
export YOLO_OFFLINE=1 HF_HUB_OFFLINE=1
for mode in full without-adetailer; do
  if [[ "$mode" == without-adetailer ]]; then mv "$ad" "$lab/disabled-adetailer"; fi
  python -u launch.py --skip-prepare-environment --skip-torch-cuda-test --always-cpu \
    --all-in-fp32 --no-download-sd-model --skip-load-model-at-start \
    --port 17862 >"$lab/webui.log" 2>&1 &
  pid=$!
  trap 'kill "$pid" 2>/dev/null || true; tail -n 150 "$lab/webui.log"' EXIT
  for _ in {1..180}; do
    kill -0 "$pid"
    if curl --max-time 4 -fs http://127.0.0.1:17862/config >/dev/null; then break; fi
    sleep 2
  done
  curl --max-time 4 -fsS http://127.0.0.1:17862/config >/dev/null
  MODE="$mode" python -u "$ext/tests/live/browser.py"
  kill "$pid"
  wait "$pid" || true
  trap - EXIT
done
