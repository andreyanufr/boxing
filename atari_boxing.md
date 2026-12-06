# Two-agent Atari Boxing

## Goal and installation

Run Atari 2600 Boxing headlessly on Linux with two independent local vision-language models (OpenVINO or PyTorch in either slot). Use PettingZoo's `boxing_v2.parallel_env`, not RetroArch or Stable Retro. There is no character selection, Genesis core, BIOS, desktop input, or Mortal Kombat ROM.

From the repository root, run `./install_boxing.sh`, then `env/bin/python smoke_run.py`. The installer creates `env`, installs the Atari dependencies, and copies Boxing from the installed ALE-Py package to `atari_roms/ROM/boxing/boxing.bin`. Use only assets you are entitled to use; do not redistribute the ROM. The smoke check resets the game but does not run inference. Qwen additionally requires compatible `optimum-intel[openvino]`, Transformers, PyTorch and a local vision export with processor configs. The game installer does not install this model stack. Recording requires FFmpeg with libx264 on PATH.

## Run

Verified on Linux with Python 3.14.4, PettingZoo 1.28.0, ALE-Py 0.12.1, multi-agent-ale-py 0.1.12, OpenVINO 2026.5.0, Optimum Intel 2.4.0.dev0+c38cbc0, Transformers 5.15.1 and Pillow 13.0.0. Run `env/bin/python -m unittest test_boxing` for asset-free action and worker policy checks.

```bash
HF_HUB_OFFLINE=1 env/bin/python -m mk_duel \
  --model1 Qwen3.8-27B-int3-ov --model2 Qwen3.8-27B-int3-ov \
  --inference-timeout-ms 120000 --dry-run
```

Dry run records one joint step and requires two valid model answers; use it as a preflight. Remove `--dry-run` for a match. `--max-frames` (alias `--max-steps`) caps joint decision steps (default 1000); `--frames-per-decision` sets how many game frames each joint decision is held for (default 6; 1 reproduces per-frame control); `--fps` sets playback speed (30), not inference pacing. `--seed` defaults to 1. Both model paths are required. `--device` defaults to CPU, `--startup-timeout-seconds` to 300, `--rom-root` to the project's `atari_roms`. `--output` defaults to a new timestamped MP4 under `artifacts/`. See `env/bin/python -m mk_duel --help`.

## Decision and timing contract

Before step 0 each model sees the reset frame and writes itself one strategy note (up to 96 new tokens, within the startup timeout). This does not advance the game. Only that worker reuses its note. Set `--max-new-tokens` to a positive integer to limit each action reply (default 32). Both the planning prompt and every action prompt state the exact per-step limit. Action turns prefill `{"action":` at the start of the assistant reply; a truncated or invalid JSON reply still results in neutral input.

P1 is `first_0` (white); P2 is `second_0` (black). Both see the same unannotated RGB image (210 rows by 160 columns, upscaled 2x with nearest-neighbour before the processor), step index, cumulative environment rewards, and (after step 0) their own previous applied action and per-step reward delta before acting. The screen supplies scores and clock; returns are not absolute scoreboard values. Coordinates, health, and exact timer telemetry are not extracted. Rules, joystick mapping, and per-slot instructions are editable in `mk_duel/instructions/`.

Each worker loads one model and processor from local files without remote code. An export with `openvino_language_model.xml` uses `OVModelForVisualCausalLM` on `--device` (splitting CPU `INFERENCE_NUM_THREADS` evenly when both slots use OpenVINO on CPU). A Transformers PyTorch checkpoint uses `AutoModelForMultimodalLM` with Accelerate's balanced device map across all visible CUDA GPUs; CPU/disk offload and partial GPU coverage are rejected. Set `CUDA_VISIBLE_DEVICES` before launching to limit visibility. Two PyTorch slots must fit concurrently. For a mixed run, install `accelerate` in the project environment, download `Qwen/Qwen3.8-27B` with `env/bin/hf download Qwen/Qwen3.8-27B --local-dir /path/to/Qwen3.8-27B`, and substitute that directory for either model in the dry-run command above.

Both Qwen workers (`model_type=qwen3_5`) keep private inference caches across turns, including the planning note, recent images and replies. Each new turn reports the joystick ID actually applied for that player (including neutral fallback) and that player's reward delta from the previous step. When a continuation would exceed the 8192-token cache target (or the model's smaller context limit), the worker drops old images and rebuilds from the rules, original note, recent private applied-action history (last 40 steps), and the previous + current frames. Other model types receive the same text history and frames without cross-turn cache reuse.

Accept exactly one JSON object with one integer `action` in 0..17; hold it for `--frames-per-decision` consecutive `game.step` calls, stopping early on termination. Boxing punches only on a new FIRE press, so a fire action (1, 10–17) presses FIRE for `min(2, max(1, frames_per_decision // 2))` frames and then continues with its direction-only equivalent; with a 1-frame hold FIRE is never released. The rules prompt states this hold length and fire release behavior. Neither text nor paths from the model are executed. Both inputs reach the same `game.step` calls; rewards are summed over the held frames. Step 0 uses the reset image; recorded frames for step 0 show all held game frames after that decision. Stop on termination, truncation, or the step limit. The scoring rules and action table follow the [PettingZoo Boxing reference](https://pettingzoo.farama.org/environments/atari/boxing/).

Use independent monotonic wall-clock budgets (default 200 ms). A malformed answer applies neutral (0) for that step. A timeout or inference failure disables that worker for the remainder of the run; subsequent inputs are neutral, with no automatic reload. A model load failure stops startup. Real two-model CPU decisions on this host took about 30 seconds: the default is a deadline, not a performance claim. Game time waits for decisions; playback speed is independent.

## Artifacts and acceptance

Keep one JSONL row per joint decision and all held game frames in the MP4 (total MP4 frames equal the sum of `frames` across JSONL rows), plus a run manifest with both model paths, dependency versions, seed, ROM hash, device and configuration. Show player identities, model names, decision statuses and step number on every recorded frame. Log bounded raw outputs, applied actions, wall-clock latency, rewards, and termination flags. Never overwrite an existing recording. Do not share model files or ROM contents in logs.

Acceptance: reset the installed game; verify both controller slots and the 18-value mapping; exercise valid, invalid and timed-out decisions; run two local Qwen models on the same Boxing observation; verify frame count against sidecar rows. Do not claim a full match from a one-step preflight.