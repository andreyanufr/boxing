"""Run a headless two-model PettingZoo Atari Boxing match."""

import argparse
import hashlib
import json
import signal
import sys
from contextlib import ExitStack
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

from .agents import BOT_MODEL, RANDOM_MODEL, RELEASE, Players, builtin_model_name, is_builtin_model, press_frames
from .boxing import ROM_ROOT, open_game
from .recording import recording


def arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('--model1', '--model2'):
        parser.add_argument(option, required=True, type=Path,
                            help=f'local model directory, "{RANDOM_MODEL}", or "{BOT_MODEL}"')
    parser.add_argument('--rom-root', type=Path, default=ROM_ROOT)
    parser.add_argument('--device', default='CPU')
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--fps', type=int, default=30)
    parser.add_argument('--max-frames', '--max-steps', dest='max_frames', type=int, default=1000,
                        help='maximum joint decision steps (default: 1000)')
    parser.add_argument('--max-new-tokens', type=int, default=40, help='maximum generated tokens per action (default: 40)')
    parser.add_argument('--frames-per-decision', type=int, default=6,
                        help='game frames each chosen action is held for (default: 6)')
    parser.add_argument('--random-warmup', type=int, default=0,
                        help='number of initial steps where models choose random actions instead of generating (default: 0)')
    parser.add_argument('--inference-timeout-ms', type=int, default=200)
    parser.add_argument('--startup-timeout-seconds', type=int, default=300)
    parser.add_argument('--dry-run', action='store_true', help='require two valid decisions and record one joint step')
    parser.add_argument('--output', type=Path, default=Path('artifacts') / datetime.now().strftime('boxing-%Y%m%d-%H%M%S-%f.mp4'))
    args = parser.parse_args(argv)
    for key in ('max_frames', 'max_new_tokens', 'frames_per_decision', 'fps', 'startup_timeout_seconds', 'inference_timeout_ms'):
        if getattr(args, key) <= 0:
            parser.error(f'{key} must be positive')
    if args.seed < 0 or args.random_warmup < 0 or args.output.suffix.lower() != '.mp4':
        parser.error('use nonnegative seed and random_warmup and an .mp4 output')
    for path in (args.model1, args.model2):
        if not is_builtin_model(path) and not path.is_dir():
            parser.error(f'local model directory not found: {path}')
    return args


def run(args):
    models = {
        slot: builtin_model_name(path) or path.resolve()
        for slot, path in (('first_0', args.model1), ('second_0', args.model2))
    }
    names = {slot: builtin_model_name(path) or path.name for slot, path in models.items()}
    manifest = {**vars(args), 'models': models, 'backend': 'boxing_v2.parallel_env',
                'versions': {name: version(name) for name in ('pettingzoo', 'ale-py', 'multi-agent-ale-py',
                             'openvino', 'optimum-intel', 'transformers', 'pillow', 'numpy')}}
    print(json.dumps(manifest, default=str), flush=True)
    with ExitStack() as stack:
        game = open_game(args.rom_root)
        stack.callback(game.close)
        obs, _ = game.reset(seed=args.seed)
        if list(obs) != list(models) or list(game.unwrapped.action_mapping) != list(range(18)):
            raise RuntimeError('unexpected Boxing controller mapping')
        manifest['rom_sha256'] = hashlib.sha256((args.rom_root / 'ROM/boxing/boxing.bin').read_bytes()).hexdigest()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        for path in (args.output, args.output.with_suffix('.jsonl'), args.output.with_suffix('.manifest.json')):
            if path.exists():
                raise FileExistsError(f'refusing to replace {path}')
        args.output.with_suffix('.manifest.json').write_text(json.dumps(manifest, default=str, indent=2))
        players = Players()
        stack.callback(players.close)
        players.start(models, args.device, args.startup_timeout_seconds, obs['first_0'], args.max_new_tokens,
                      args.frames_per_decision, seed=args.seed,
                      random_warmup=0 if args.dry_run else args.random_warmup)
        append = stack.enter_context(recording(args.output, args.fps, names))
        returns = dict.fromkeys(models, 0)
        last_applied = {}
        last_rewards = {}
        for step in range(1 if args.dry_run else args.max_frames):
            decisions = players.decide(obs['first_0'], {'step': step, 'returns': returns}, args.inference_timeout_ms/1000,
                                       last_applied, last_rewards)
            applied = {slot: item['action'] for slot, item in decisions.items()}
            rewards = dict.fromkeys(models, 0)
            released = {slot: RELEASE.get(choice, choice) for slot, choice in applied.items()}
            step_frames = []
            for frames in range(1, args.frames_per_decision+1):
                held = applied if frames <= press_frames(args.frames_per_decision) else released
                obs, frame_rewards, terminated, truncated, _ = game.step(held)
                for slot, reward in frame_rewards.items():
                    rewards[slot] += int(reward)
                frame = obs.get('first_0')
                step_frames.append(frame if frame is not None else game.render())
                if not game.agents or all(terminated.values()) or all(truncated.values()):
                    break
            last_applied = applied
            last_rewards = rewards
            for slot in models:
                returns[slot] += rewards[slot]
            append(step_frames, dict(step=step, timestamp=datetime.now(timezone.utc).isoformat(),
                   frames=frames, models=names, decisions=decisions, rewards=rewards, returns=returns,
                   terminated=terminated, truncated=truncated))
            if args.dry_run and any(item['status'] != 'ok' for item in decisions.values()):
                raise RuntimeError(f'dry run required two valid decisions: {decisions}')
            if not game.agents or all(terminated.values()) or all(truncated.values()):
                break
    print(f'Recorded {step+1} joint steps: {args.output}')


def interrupt(signum, frame):
    raise KeyboardInterrupt


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, interrupt)
    try:
        run(arguments())
    except (OSError, RuntimeError, ValueError, EOFError, ImportError) as exc:
        sys.exit(f'Boxing startup/match failed: {exc}')