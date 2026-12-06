# Project Specification: Two-Agent Mortal Kombat Emulator

## 1. Goal

Build a reproducible Python project that runs a two-player Mortal Kombat
match in a Linux environment and lets two independently loaded
vision-language models control the two fighters.

Each model receives the current game frame, relevant game-state
information when available, the game rules, its own character-control
instructions, and a strict description of the controller commands it is
allowed to issue. On every game step, each model must return one valid
controller action within a configurable inference-time budget.

The application must record the match to a video file. The recording
must make it unambiguous which model controlled each fighter.

Prioritize reliability, reproducibility, clear failure handling, and
measurable timing over clever but fragile automation.

## 2. Important feasibility and design constraints

1.  **Do not assume that a Sega ROM, emulator, or game assets are
    included.** The project must not download, distribute, or bundle
    copyrighted ROMs or BIOS files. The user must provide legally
    obtained game files and configure their paths.

2.  **Choose and document an emulator integration before implementing
    the agent loop.** Investigate Linux-compatible options such as
    RetroArch/Libretro with a compatible Sega Genesis/Mega Drive core,
    or another emulator with a stable programmatic interface. Confirm
    that the selected game version is actually compatible. Mortal Kombat
    titles and releases differ by platform; do not assume every title
    has a Genesis version.

3.  **Prefer deterministic frame stepping and programmatic controller
    input.** Avoid controlling the emulator through fragile desktop
    mouse/keyboard automation if a supported emulator API, Libretro
    interface, scripting interface, or virtual gamepad is available.

4.  **Do not assume that `OVModelForVisualCausalLM` accepts arbitrary
    game-state dictionaries or that every model supports the same image
    and prompt format.** Inspect the installed Optimum Intel/OpenVINO
    version and the selected model's processor/tokenizer/configuration.
    Implement a model adapter and validate the actual input/output
    contract at startup.

5.  **The requested interface is:**

    ``` python
    from optimum.intel.openvino import OVModelForVisualCausalLM
    ```

    Use it for both models where supported. Load each model
    independently and report a clear, actionable error if a model cannot
    be loaded with this class. Do not silently substitute a different
    model class.

6.  **Hard inference deadlines require process isolation.** A Python
    thread timeout does not reliably stop an in-progress native
    inference call. Run each model in a separately managed worker
    process (or use another mechanism that can reliably terminate and
    restart a stuck inference worker). Explain this design in the
    documentation.

7.  **Separate game time from wall-clock inference time.** The emulator
    should advance according to a deliberate frame-stepping policy. A
    slow model must not cause unbounded game-loop stalls. Define what
    happens when an agent misses its deadline.

## 3. Required command-line interface

Provide an executable entry point, for example:

``` bash
python -m mk_duel \
  --model1 /path/to/model_one \
  --model2 /path/to/model_two
```

### Required arguments

-   `--model1`: required model identifier or local model directory for
    Player 1.
-   `--model2`: required model identifier or local model directory for
    Player 2.

The program must fail during argument validation if either model
argument is missing.

### Optional arguments

-   `--inference-timeout-ms`: maximum allowed inference wall-clock time
    per model action, in milliseconds. Default: `200`.
-   `--player1-character`: Player 1 character. Default: `Sub-Zero`.
-   `--player2-character`: Player 2 character. Default: `Scorpion`.
-   `--rom`: path to the user-provided game ROM, if required by the
    selected emulator.
-   `--emulator-config`: emulator/core configuration path.
-   `--output`: output video path. Use a timestamped file in an
    `artifacts/` directory by default.
-   `--fps`: target recording/frame rate where meaningful.
-   `--seed`: random seed for project-controlled randomness.
-   `--device`: OpenVINO device selection, such as `CPU` or an available
    accelerator. Default to a safe documented choice, normally `CPU`.
-   `--log-level`: logging verbosity.
-   `--max-frames` or `--match-timeout-seconds`: optional safety limit
    to prevent unattended infinite runs.

Validate all arguments before starting the emulator. Validate that the
timeout is positive. Character names must be checked against the
selected game's available character roster when that information can be
obtained. If the requested character cannot be selected, fail clearly
rather than silently choosing another.

At startup, print and log the resolved configuration, model identifiers,
character assignments, emulator/core, timeout, and output path. Do not
print secrets or access tokens.

## 4. Model loading and model adapters

Load two independent models using `OVModelForVisualCausalLM`:

``` python
from optimum.intel.openvino import OVModelForVisualCausalLM
```

Load each model once at startup, not once per frame. Use the model's
corresponding processor/tokenizer as required by its actual
configuration. If the two models have different preprocessing
requirements, keep their preprocessing independent.

Implement a common adapter interface, for example:

``` python
class FightingAgent:
    def load(self) -> None: ...
    def choose_action(self, observation: "Observation") -> "AgentAction": ...
    def close(self) -> None: ...
```

The adapter must:

-   Build a prompt from the agent instruction file, game rules, action
    schema, and current observation.
-   Pass the game image using the image-input mechanism supported by
    that model and processor.
-   Parse the model response into a strict structured action.
-   Reject malformed, incomplete, out-of-range, or unsupported commands.
-   Never execute arbitrary code returned by a model.
-   Record raw model output for debugging, subject to configurable
    log-size limits.
-   Support deterministic generation settings where supported (for
    example, low temperature).
-   Avoid including unnecessary history by default. If history is added,
    bound its size and document the policy.

At startup, run a small validation/inference test for each model if
practical. Verify that both models can accept an image and produce a
parseable action before starting the match.

## 5. Per-agent instruction files and game rules

Each model must receive the following information on every decision,
either embedded in a persistent system prompt where supported or
assembled into the per-step prompt:

1.  **Game rules file**: shared rules describing the game, round
    structure, win conditions, available mechanics, and any known
    control mappings.
2.  **Character instruction file**: a separate file for the character
    controlled by that agent. It should describe that character's moves,
    strategic priorities, defensive options, and any character-specific
    command combinations.
3.  **Controller command specification**: the exact set of controller
    inputs the model may emit, including how long the input is held.
4.  **Current observation**: the latest frame and any available
    structured game-state fields.

Suggested project layout:

``` text
mk-duel/
  README.md
  pyproject.toml
  configs/
    emulator.yaml
  instructions/
    game_rules.md
    characters/
      sub_zero.md
      scorpion.md
    controller_actions.md
  src/
    mk_duel/
      __init__.py
      __main__.py
      cli.py
      config.py
      emulator/
        __init__.py
        base.py
        libretro.py
      agents/
        __init__.py
        base.py
        openvino_vlm.py
        worker.py
        protocol.py
      observation/
        __init__.py
        capture.py
        state.py
      recording/
        __init__.py
        video.py
        overlay.py
      orchestration/
        __init__.py
        match.py
        timing.py
      validation/
        __init__.py
        action_parser.py
  tests/
    unit/
    integration/
  artifacts/
  logs/
```

The instruction files must be editable without changing Python source
code. Include initial example files, but label any unverified
game-specific move mappings as assumptions that must be checked against
the actual game and emulator configuration.

## 6. Controller action protocol

Define a small, explicit action vocabulary. The model must be told that
it may only use these controls and must return exactly one structured
action per decision.

The actual button names and combinations must be mapped to the selected
emulator's controller layout. Do not assume that Sega controller labels,
emulator button names, and in-game controls are identical.

A recommended logical action schema is:

``` json
{
  "buttons": ["LEFT", "PUNCH"],
  "frames": 1
}
```

Possible logical controls (enable only those supported by the configured
controller):

-   `UP`
-   `DOWN`
-   `LEFT`
-   `RIGHT`
-   `PUNCH`
-   `KICK`
-   `BLOCK`
-   `START`

The project may expose separate punch/kick strengths or additional
buttons only if the selected game/controller supports them and the
mapping is documented.

Rules:

-   `buttons` must be a list of known values.
-   Duplicate buttons are invalid.
-   `frames` must be an integer within a configured safe range. Prefer
    one game frame per decision initially; allow short holds only if the
    orchestration design explicitly supports them.
-   No arbitrary strings, shell commands, emulator commands, or code are
    permitted.
-   An empty button list means neutral input.
-   Reject contradictory directional combinations (for example, `LEFT`
    and `RIGHT` simultaneously), unless the emulator/game semantics
    explicitly require them.
-   Normalize and validate every action before sending it to the
    emulator.
-   Log the validated action and the model that produced it.

If JSON generation is unreliable for a model, support a carefully
specified parser for a minimal textual grammar, but normalize the result
into the same internal action object. Do not use permissive substring
matching that can turn malformed output into unintended button presses.

## 7. Observation supplied on every game step

At every decision step, capture the current game frame and provide it to
both agents. Each agent receives the same underlying game state, but its
prompt must identify its own player slot and character.

The observation should include:

### Required

-   Current game screenshot/frame.
-   Agent's player index (Player 1 or Player 2).
-   Agent's character name.
-   Opponent's character name.
-   Frame number or monotonically increasing step index.

### Include when available and reliable

-   Own character position `(x, y)`.
-   Opponent character position `(x, y)`.
-   Own health/life value.
-   Opponent health/life value.
-   Remaining round timer.
-   Current round number and score.
-   Facing direction of each character.
-   Current animation/state (standing, crouching, jumping, hit,
    blocking, knocked down, etc.).
-   Distance between fighters.
-   Whether the round or match has ended.

Represent the structured fields in a documented `Observation` object.
Include units, coordinate origin, and normalization rules. Use `null` or
an explicit `unknown` state when a value cannot be extracted; never
invent values.

### State extraction

Use the most reliable available source in this order:

1.  Emulator-provided memory/state access or game-specific telemetry, if
    available and legally/technically appropriate.
2.  A documented game-state interface exposed by the emulator/core.
3.  Computer vision on the captured frame, using a separately testable
    module.
4.  Omit unavailable fields.

Do not assume health bars, timer digits, or player coordinates can be
read perfectly. If computer vision is used, report confidence and allow
uncertain values to be marked unknown. The raw frame remains the
authoritative visual input.

The prompt should clearly distinguish observed facts from estimates.

## 8. Game loop, concurrency, and timing

The two agents must make decisions independently for the same game step.
The game loop should coordinate them without allowing one slow agent to
block the other indefinitely.

Recommended high-level sequence:

1.  Advance/capture the emulator at the defined decision boundary.
2.  Build one immutable observation snapshot.
3.  Submit that snapshot to both agent worker processes concurrently.
4.  Start an independent wall-clock deadline for each agent.
5.  Collect each response until its deadline.
6.  Validate each response.
7.  For an invalid response, exception, worker crash, or timeout, apply
    the configured fallback action (default: neutral input).
8.  Apply both players' actions at the same logical game step.
9.  Record the resulting frame and metadata.
10. Repeat until the match ends or a safety limit is reached.

The exact ordering of capture, action application, and frame advancement
must be documented and tested so that there is no off-by-one ambiguity.
A recommended convention is to label each action with the frame on which
it takes effect and record that association in metadata.

### Inference deadline requirements

-   Default timeout: `200 ms` per agent per decision.
-   The timeout is measured with a monotonic wall clock, not emulator
    time.
-   Both agents receive their own full timeout concurrently; the
    effective wait should be close to the slower agent's response time,
    not the sum of both timeouts.
-   A timeout must not freeze the emulator indefinitely.
-   A Python thread timeout alone is insufficient for reliably stopping
    native inference. Use separate worker processes or another
    enforceable isolation boundary.
-   On timeout, terminate/restart the affected worker according to a
    documented policy. Avoid repeatedly spawning expensive model loads
    every frame; design worker recovery carefully.
-   Apply neutral input on timeout by default. Make fallback behavior
    configurable only if it remains safe and deterministic.
-   Track latency per agent: median, p95, maximum, timeout count,
    invalid-action count, and worker restart count.
-   Record whether each action was generated on time, timed out, or
    replaced by fallback.

### Real-time versus accelerated execution

Document whether the emulator runs in real time or as fast as possible.
If the emulator is stepped faster than real time, the 200 ms inference
deadline still refers to wall-clock time. Provide a pacing option if
needed. Do not claim real-time performance unless it is measured.

## 9. Video recording and attribution

Record the match to a video file, preferably MP4 using a widely
supported codec such as H.264 when available. If the codec is
unavailable, report the issue and provide a documented fallback such as
AVI/MJPEG.

The recording must clearly identify which model controlled each
character throughout the match.

At minimum, draw a persistent overlay on every recorded frame with:

-   Player 1 character and model identifier.
-   Player 2 character and model identifier.
-   A clear left/right or P1/P2 color/label distinction.
-   Current frame number.
-   Optional per-agent latest action and inference latency.
-   A visible timeout/fallback indicator when an agent misses its
    deadline.

Do not rely only on audio or on a separate log to identify model
ownership. The attribution must be visible in the video itself.

Also save a machine-readable sidecar file (JSON or JSONL) containing,
per frame/decision:

-   Frame index and timestamp.
-   Player-to-model and player-to-character mapping.
-   Actions selected and actions actually applied.
-   Raw or normalized model response (with size limits).
-   Inference duration and deadline outcome.
-   Health, timer, and coordinates when available.
-   Emulator/game status and any errors.

Ensure video and metadata frame indices can be correlated. Flush/close
the video writer and sidecar cleanly on normal exit, exceptions, and
termination signals where possible.

## 10. Emulator integration

Create an emulator abstraction so the agent orchestration does not
depend on one specific emulator:

``` python
class Emulator:
    def start(self, config) -> None: ...
    def reset(self) -> None: ...
    def step(self, player1_action, player2_action) -> "Frame": ...
    def get_frame(self) -> "Frame": ...
    def get_state(self) -> "Optional[GameState]": ...
    def close(self) -> None: ...
```

Requirements:

-   Support Linux.
-   Prefer deterministic stepping and direct controller injection.
-   Configure the correct game core and controller ports.
-   Support simultaneous input for both players.
-   Provide a reproducible way to select characters, start a match, and
    handle menus. If menu automation is not reliable, document the
    required manual setup and provide a clear pause/ready state.
-   Detect emulator startup failure and game-load failure.
-   Capture frames without relying on a visible desktop window if the
    emulator supports headless/off-screen operation.
-   Keep emulator logs and configuration available for debugging.
-   Do not bundle copyrighted ROMs, BIOS files, or game assets.

Implement one working emulator backend first. Keep other backends out of
scope until the first is tested end to end.

## 11. Match orchestration and fairness

Both agents must receive observations from the same frame and have the
same inference deadline. Do not give one agent extra information that
the other does not receive, except for its own player identity and
character-specific instructions.

The project should define:

-   Whether agents are prompted independently or in a shared request.
-   How simultaneous actions are applied.
-   How invalid or late actions are handled.
-   Whether a previous action is repeated or neutral input is used.
    Default to neutral input for safety and reproducibility.
-   Whether the match pauses during menu selection or loading.
-   How round transitions and match completion are detected.

Avoid hidden asymmetries such as sequentially giving Player 2 a newer
frame than Player 1.

## 12. Logging, diagnostics, and reproducibility

Use structured logs with timestamps and player identifiers. Log at
least:

-   Resolved configuration.
-   Emulator and core version.
-   OpenVINO and Optimum Intel versions.
-   Model identifiers and device configuration.
-   Frame/step index.
-   Inference start/end and duration.
-   Parsed action and applied action.
-   Timeout, parser error, worker crash, and fallback events.
-   Video and metadata output paths.

Add a run manifest (JSON) containing the configuration, dependency
versions, model identifiers, ROM file hash (not the ROM contents),
emulator/core version, seed, and output file names. Do not upload ROMs
or model files.

Provide a `--dry-run` or validation mode that checks arguments, model
loading, emulator availability, controller mapping, output directory
writability, and video encoding without starting a full match where
feasible.

## 13. Testing requirements

Write automated tests for:

### Unit tests

-   CLI required arguments and defaults.
-   Timeout validation.
-   Action parsing and validation.
-   Character instruction loading.
-   Prompt construction.
-   Observation serialization.
-   Timeout/fallback policy.
-   Video overlay attribution.
-   Sidecar metadata serialization.

### Integration tests

-   Both model workers can load and answer a test observation.
-   Both players' inputs reach the correct controller ports.
-   A synthetic or test frame can be recorded with the correct overlays.
-   A slow or deliberately stuck worker is terminated/recovered and does
    not block the match indefinitely.
-   Invalid model output produces a safe fallback action.
-   Video and metadata frame indices remain aligned.

### End-to-end test

Run a short match using user-provided ROM/model assets and verify:

-   Both characters are selected correctly.
-   Both models control the intended player.
-   Every decision uses the corresponding current frame.
-   The deadline is enforced independently for both models.
-   The output video visibly labels both model/character assignments.
-   Logs and sidecar metadata are complete.

Tests must not require copyrighted game assets in the repository. Use
mocks or synthetic frames for CI.

## 14. Error handling and graceful shutdown

Handle and report:

-   Missing or invalid ROM/game configuration.
-   Emulator executable/core unavailable.
-   Unsupported game or controller mapping.
-   Model loading or processor initialization failure.
-   OpenVINO device unavailable.
-   Model output that cannot be parsed.
-   Inference timeout or worker crash.
-   Video writer/codec failure.
-   Disk full or unwritable output directory.
-   Keyboard interrupt and termination signals.

Use `try/finally` or equivalent lifecycle management to close the
emulator, worker processes, video writer, and log files. Never leave
orphaned inference workers after normal shutdown.

If recording fails, do not silently continue as if the requested
recording succeeded. Either stop the match or explicitly switch to a
configured fallback and report it.

## 15. Performance and resource management

Two vision-language models may consume substantial RAM/VRAM and CPU
resources. The implementation must:

-   Load models once and avoid duplicate accidental copies.
-   Report memory/device configuration where possible.
-   Allow explicit OpenVINO device selection.
-   Avoid unbounded frame queues or prompt histories.
-   Bound worker IPC payloads and log sizes.
-   Avoid unnecessary image copies and resize frames according to model
    requirements.
-   Preserve the original frame for video recording even if a resized
    copy is sent to a model.
-   Measure preprocessing, inference, parsing, emulator stepping, and
    recording separately.

Do not promise that two arbitrary models can meet a 200 ms deadline.
Treat the timeout as a hard per-decision budget and expose measured
performance.

## 16. Security and robustness

-   Treat model output as untrusted input.
-   Never execute model-generated code or shell commands.
-   Do not allow model output to select file paths, modify
    configuration, or control the host outside the action protocol.
-   Validate all IPC messages and enforce payload limits.
-   Use explicit process shutdown and restart policies.
-   Keep user-provided model paths and ROM paths separate from generated
    output paths.
-   Do not log credentials or unrelated environment variables.

## 17. Documentation

The README must include:

-   Supported Linux distributions or tested environment.
-   Python version and installation instructions.
-   OpenVINO/Optimum Intel installation instructions compatible with the
    selected versions.
-   Emulator installation and core setup instructions.
-   How to provide a legally obtained ROM and configure it.
-   Controller mapping and character selection instructions.
-   Model format and compatibility requirements for
    `OVModelForVisualCausalLM`.
-   Example invocation with both required models.
-   All CLI options and defaults.
-   How to edit game rules and character instruction files.
-   Video and metadata output locations.
-   Explanation of timeout behavior and fallback actions.
-   Known limitations, especially game-state extraction accuracy and
    model latency.

Pin or constrain dependencies in `pyproject.toml` and document the
tested version matrix. Do not guess compatibility: verify the chosen
package versions in the target environment.

## 18. Suggested implementation milestones

1.  **Environment and emulator spike**: prove that the selected Mortal
    Kombat release runs on Linux, can be stepped programmatically,
    accepts two-player input, and exposes frames.
2.  **Video-only prototype**: capture and record frames with a
    persistent P1/P2 overlay.
3.  **Single-agent prototype**: load one model through
    `OVModelForVisualCausalLM`, pass a frame, parse an action, and apply
    it.
4.  **Two-agent concurrency**: load both models in isolated workers and
    enforce independent deadlines.
5.  **Instruction and observation pipeline**: add editable
    rules/character files and structured state fields.
6.  **Robustness**: implement timeout recovery, safe fallbacks,
    structured logs, and sidecar metadata.
7.  **End-to-end validation**: run a complete match and verify
    attribution, timing, and output synchronization.
8.  **Documentation and packaging**: finalize CLI, installation, tests,
    and reproducibility information.

Do not proceed to later milestones while a foundational emulator or
model compatibility assumption remains unverified.

## 19. Definition of done

The project is complete only when all of the following are true:

-   It runs on Linux using a documented, working emulator integration.
-   Both model names/paths are mandatory CLI arguments.
-   Both models are loaded through `OVModelForVisualCausalLM`.
-   Each model receives the current game frame, shared game rules, its
    character instructions, and the legal controller-action
    specification.
-   Available player coordinates, health, timer, and other state fields
    are supplied; unavailable fields are explicitly marked unknown.
-   Both agents make decisions concurrently for the same game step.
-   Each agent has an independently enforced inference timeout,
    defaulting to 200 ms.
-   Invalid, failed, or late responses cannot hang the match and result
    in a documented safe fallback.
-   Both players' actions are applied to the correct controller ports.
-   The match is recorded to a video file.
-   The video visibly identifies each character and the model
    controlling it.
-   A sidecar metadata file, logs, and run manifest are produced.
-   Automated tests cover parsing, timing, fallback, attribution, and
    core integration behavior.
-   The README documents setup, limitations, and reproducible execution.

## 20. Final engineering guidance

Favor a small, testable architecture over a monolithic script. Keep
emulator I/O, model inference, action validation, observation
extraction, match orchestration, and recording in separate modules.

The most important early risk is the emulator interface: prove
programmatic frame stepping and two-player controller input before
investing in the model pipeline. The second major risk is model
compatibility and latency: benchmark both selected models with
representative frames before assuming the 200 ms deadline is achievable.

When a requirement cannot be supported by the selected emulator, game
build, or model, report the limitation explicitly and implement the
closest safe, testable alternative. Never simulate successful state
extraction, deadline enforcement, or video attribution when those
features have not actually been verified.
