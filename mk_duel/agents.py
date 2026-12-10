import json
import multiprocessing
import os
import random
from multiprocessing.connection import wait
from pathlib import Path
from time import monotonic

from .bot import BoxingBot


RULES = Path(__file__).with_name('instructions')
RANDOM_MODEL = 'random'
BOT_MODEL = 'bot'
BUILTIN_MODELS = {RANDOM_MODEL, BOT_MODEL}
IMAGE_SCALE = 2
HISTORY_WINDOW = 40
MAX_CACHE_TURNS = 8
STALL_TEMPERATURE = 0.6
ACTION_PREFILL = '{"me":"'
# Boxing throws a punch only on a new FIRE press, so fire actions are released after the press frames.
RELEASE = {1: 0, **{fire: fire - 8 for fire in range(10, 18)}}


def builtin_model_name(spec):
    name = str(spec).lower()
    return name if name in BUILTIN_MODELS else None


def is_random_model(spec):
    return builtin_model_name(spec) == RANDOM_MODEL


def is_bot_model(spec):
    return builtin_model_name(spec) == BOT_MODEL


def is_builtin_model(spec):
    return builtin_model_name(spec) is not None


def press_frames(frames_per_decision):
    return min(2, max(1, frames_per_decision // 2))


def bot_opponent_briefing():
    source = Path(__file__).with_name('bot.py').read_text().strip()
    return ('\n## Opponent Implementation (Pre-Match Intelligence)\n'
            'Your opponent in this match is the following rule-based Python bot:\n'
            f'```python\n{source}\n```\n'
            'Study its rules, thresholds, and predictable patterns to plan how to counter and beat it.')


def summarize_history(history, max_runs=6):
    if not history:
        return 'none'
    runs = []
    for item in history[-HISTORY_WINDOW:]:
        if runs and runs[-1][0] == item:
            runs[-1] = (item, runs[-1][1] + 1)
        else:
            runs.append((item, 1))
    return ', '.join(f'{act}x{count}' if count > 1 else str(act) for act, count in runs[-max_runs:])


def sample_token(logits, temperature=0.0, top_p=0.9):
    import torch

    if temperature <= 0:
        return int(logits.argmax())
    probs = torch.softmax(logits.float() / temperature, dim=-1)
    if 0 < top_p < 1.0:
        sorted_probs, sorted_indices = torch.sort(probs, descending=True)
        cumulative = torch.cumsum(sorted_probs, dim=-1)
        cutoff = cumulative > top_p
        cutoff[1:] = cutoff[:-1].clone()
        cutoff[0] = False
        sorted_probs = sorted_probs.masked_fill(cutoff, 0.0)
        sorted_probs = sorted_probs / sorted_probs.sum()
        choice = torch.multinomial(sorted_probs, 1)
        return int(sorted_indices[choice].item())
    return int(torch.multinomial(probs, 1).item())


def action(raw):
    value = json.loads(raw, object_pairs_hook=tuple)
    if not isinstance(value, tuple):
        raise ValueError('expected a JSON object')
    keys = [key for key, _ in value]
    if len(keys) != len(set(keys)):
        raise ValueError('duplicate keys in action JSON')
    mapping = dict(value)
    if set(mapping) not in ({'action'}, {'me', 'opp', 'action'}):
        raise ValueError('unexpected keys in action JSON')
    for field in ('me', 'opp'):
        if field in mapping and (not isinstance(mapping[field], str) or not mapping[field].strip()):
            raise ValueError(f'expected non-empty string for {field}')
    number = mapping['action']
    if type(number) is not int or not 0 <= number < 18:
        raise ValueError('expected an action integer from 0 to 17')
    return number


def load_model(directory, device, ov_threads=None):
    options = dict(local_files_only=True, trust_remote_code=False)
    if (Path(directory) / 'openvino_language_model.xml').is_file():
        from optimum.intel.openvino import OVModelForVisualCausalLM
        if device.upper() == 'CPU' and ov_threads:
            options['ov_config'] = {'INFERENCE_NUM_THREADS': str(ov_threads)}
        return OVModelForVisualCausalLM.from_pretrained(directory, device=device, **options), None

    import torch
    from transformers import AutoModelForMultimodalLM

    count = torch.cuda.device_count()
    if not count:
        raise RuntimeError('PyTorch multimodal inference requires a visible CUDA GPU')
    model = AutoModelForMultimodalLM.from_pretrained(directory, device_map='balanced', dtype='auto', **options)
    placements = {str(torch.device(value) if not isinstance(value, int) else torch.device('cuda', value))
                  for value in model.hf_device_map.values() if str(value) != 'disk'}
    if placements != {f'cuda:{index}' for index in range(count)} or 'disk' in model.hf_device_map.values():
        raise RuntimeError(f'Model was not fully distributed across all {count} GPUs: {model.hf_device_map}')
    return model, model.get_input_embeddings().weight.device


class QwenTurns:
    def __init__(self, model, processor):
        self.model = model
        self.tokenizer = processor.tokenizer
        self.capacity = min(8192, model.config.text_config.max_position_embeddings)
        self.reset()

    def reset(self):
        self.cache = None
        self.length = self.position = self.turns = 0
        self.pending = []

    def reply(self, batch, limit, prefill='', temperature=0.0):
        import torch

        if self.cache is not None and self.turns >= MAX_CACHE_TURNS:
            return None
        ids = batch.input_ids
        device = ids.device
        types = batch.mm_token_type_ids
        if self.cache is not None:
            boundary = self.pending + self.tokenizer.encode('<|im_end|>\n', add_special_tokens=False)
            prefix = ids.new_tensor([boundary])
            ids = torch.cat((prefix, ids), dim=1)
            types = torch.cat((torch.zeros_like(prefix), types), dim=1)
        if prefill:
            suffix = ids.new_tensor([self.tokenizer.encode(prefill, add_special_tokens=False)])
            ids = torch.cat((ids, suffix), dim=1)
            types = torch.cat((types, torch.zeros_like(suffix)), dim=1)
        if self.length + ids.shape[1] + limit > self.capacity and self.cache is not None:
            return None
        if ids.shape[1] + limit > self.model.config.text_config.max_position_embeddings:
            raise ValueError('Action history and generation budget exceed model context')
        rope = getattr(self.model, 'get_rope_index', None) or self.model.model.get_rope_index
        vision, _ = rope(ids, types, image_grid_thw=batch.image_grid_thw)
        vision = vision.to(device) + self.position
        text = torch.arange(self.length, self.length + ids.shape[1], device=device).view(1, 1, -1)
        positions = torch.cat((text, vision))
        self.position = int(vision.max()) + 1
        image = dict(pixel_values=batch.pixel_values, image_grid_thw=batch.image_grid_thw)
        eos = self.model.generation_config.eos_token_id
        stop = set(eos if isinstance(eos, (list, tuple)) else [eos])
        output = []
        self.pending = []
        with torch.inference_mode():
            for index in range(limit):
                self.length += ids.shape[1]
                result = self.model(input_ids=ids, attention_mask=ids.new_ones((1, self.length)),
                                    position_ids=positions, past_key_values=self.cache, use_cache=True,
                                    logits_to_keep=1, **image)
                self.cache = result.past_key_values
                if self.cache is None:
                    raise RuntimeError('Qwen did not return a continuation cache')
                token = sample_token(result.logits[0, -1], temperature=temperature)
                if token in stop:
                    break
                output.append(token)
                if index + 1 == limit:
                    self.pending = [token]
                    break
                ids = ids.new_tensor([[token]])
                positions = ids.new_tensor([self.length, self.position, self.position, self.position]).view(4, 1, 1)
                self.position += 1
                image = {}
        self.turns += 1
        return prefill + self.tokenizer.decode(output, skip_special_tokens=True)


def worker(pipe, directory, device, slot, initial_frame, max_new_tokens, frames_per_decision,
           ov_threads=None, seed=None, opponent_is_bot=False):
    try:
        if is_random_model(directory):
            rng = random.Random(f'{seed}:{slot}') if seed is not None else random.Random()
            pipe.send(('ready', ''))
            while True:
                pipe.recv()
                pipe.send(('result', json.dumps({'action': rng.randrange(18)})))
        if is_bot_model(directory):
            bot = BoxingBot(slot)
            pipe.send(('ready', ''))
            while True:
                frame, state = pipe.recv()
                pipe.send(('result', json.dumps({'action': bot.decide(frame, state)})))

        from transformers import AutoProcessor
        from PIL import Image

        instructions = '\n'.join((RULES / file).read_text() for file in ('boxing.md', f'{slot}.md'))
        if frames_per_decision == 1:
            instructions += ('\nEach action you choose is applied for 1 game frame '
                             '(about 0.02 s at 60 frames per second) before you see the next image. '
                             'Your boxer moves about 1 pixel per frame in the chosen direction. '
                             'FIRE is not automatically released on a 1-frame hold, so follow a FIRE step '
                             'with a non-FIRE step before punching again.')
        else:
            pressed = press_frames(frames_per_decision)
            instructions += (f'\nEach action you choose is held for {frames_per_decision} consecutive game frames '
                             f'(about {frames_per_decision/60:.2f} s at 60 frames per second) before you see the next image. '
                             'Your boxer moves about 1 pixel per frame in the chosen direction. '
                             f'An action with FIRE presses fire for the first {pressed} '
                             f'{"frame" if pressed == 1 else "frames"} '
                             'and then releases it, so every FIRE action throws one fresh punch.')
        processor = AutoProcessor.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
        model, input_device = load_model(directory, device, ov_threads=ov_threads)
        turns = QwenTurns(model, processor) if model.config.model_type in ('qwen3_5', 'qwen3_5_moe') else None

        def generate(frames, prompt, limit, prefill='', temperature=0.0):
            content = []
            for frame in frames:
                image = Image.fromarray(frame)
                image = image.resize((image.width*IMAGE_SCALE, image.height*IMAGE_SCALE), Image.Resampling.NEAREST)
                content.append({'type': 'image', 'image': image})
            content.append({'type': 'text', 'text': prompt})
            message = [{'role': 'user', 'content': content}]
            batch = processor.apply_chat_template(message, tokenize=True, enable_thinking=False,
                    add_generation_prompt=True, return_dict=True, return_tensors='pt')
            if input_device is not None:
                batch = batch.to(input_device)
            if turns is not None:
                return turns.reply(batch, limit, prefill=prefill, temperature=temperature)
            if prefill:
                import torch
                suffix = batch.input_ids.new_tensor([processor.tokenizer.encode(prefill, add_special_tokens=False)])
                batch['input_ids'] = torch.cat((batch.input_ids, suffix), dim=1)
                if 'attention_mask' in batch:
                    batch['attention_mask'] = torch.cat((batch.attention_mask, torch.ones_like(suffix)), dim=1)
                if 'mm_token_type_ids' in batch:
                    batch['mm_token_type_ids'] = torch.cat((batch.mm_token_type_ids, torch.zeros_like(suffix)), dim=1)
                if 'token_type_ids' in batch:
                    batch['token_type_ids'] = torch.cat((batch.token_type_ids, torch.zeros_like(suffix)), dim=1)
            gen_kwargs = dict(max_new_tokens=limit, do_sample=temperature > 0)
            if temperature > 0:
                gen_kwargs.update(temperature=temperature, top_p=0.9)
            tokens = model.generate(**batch, **gen_kwargs)
            prefix = 0 if getattr(model.config, 'is_encoder_decoder', False) else batch.input_ids.shape[1]
            return prefill + processor.decode(tokens[0, prefix:].tolist(), skip_special_tokens=True)

        budget = f'Each game step has a limited generation budget of at most {max_new_tokens} new tokens.'
        pre_match = instructions + (bot_opponent_briefing() if opponent_is_bot else '')
        note = generate([initial_frame], pre_match + '\n' + budget +
                        '\nPre-match planning only: the JSON rule applies during gameplay, not to this note. '
                        'Write a short practical reminder to yourself for choosing joystick inputs from future frames. '
                        'Use plain text; do not choose an action yet.', 256 if opponent_is_bot else 256)
        print(directory)
        print(note)
        pipe.send(('ready', ''))
        history = []
        previous_return = 0
        stalled_steps = 0
        stall_limit = max(4, round(48 / frames_per_decision))
        previous_frame = initial_frame
        while True:
            frame, state = pipe.recv()
            if 'last_applied' in state:
                applied = state['last_applied']
                current_return = state['returns'][slot]
                if current_return != previous_return:
                    stalled_steps = 0
                else:
                    stalled_steps += 1
                history.append(applied)
                previous_return = current_return
            prompt = ('Current state: ' + json.dumps(state) + '\n' + budget +
                      ' Return only the required JSON: {"me":"<pos>","opp":"<pos>","action":N}.')
            stalled = stalled_steps >= stall_limit
            temperature = STALL_TEMPERATURE if stalled else 0.0
            if stalled:
                recent = history[-stall_limit:]
                fire_count = sum(1 for act in recent if act == 1 or act >= 10)
                if len(set(recent)) == 1:
                    lead = f'STALLED: action {applied} repeated for {stalled_steps} steps with 0 points. Do NOT repeat {applied}.'
                else:
                    lead = f'STALLED: no score change for {stalled_steps} steps (recent: {summarize_history(recent)}).'
                if fire_count >= len(recent) // 2:
                    advice = ('Your punches are MISSING (0 points). STOP repeating that punch and do NOT push into an orange border! '
                              'Use a movement-only action (2-9) to change your vertical row or move diagonally toward the ring center and realign one glove with the opponent\'s nose/head.')
                else:
                    advice = ('You have been moving without attacking. '
                              'If you are beside the opponent with either glove near their nose/head level, ATTACK NOW with Fire (1) or Direction+Fire (10-17) toward them! '
                              'Otherwise move diagonally (6-9) to get beside them and align one glove with their nose/head.')
                prompt = f'{lead} Look carefully at where your boxer and the opponent are in the image. {advice}\n' + prompt
            force_reset = stalled and stalled_steps % stall_limit == 0
            raw = (generate([frame], prompt, max_new_tokens, prefill=ACTION_PREFILL, temperature=temperature)
                   if turns is not None and not force_reset else None)
            if raw is None:
                if turns is not None:
                    turns.reset()
                reset_frames = [previous_frame, frame] if previous_frame is not None and history else [frame]
                image_note = 'Images: previous frame, then current frame.\n' if len(reset_frames) == 2 else ''
                prompt = (instructions + '\nYour pre-match reminder: ' + json.dumps(note) +
                          '\nYour recent applied actions (oldest first): ' + summarize_history(history) +
                          '\n' + image_note + prompt)
                raw = generate(reset_frames, prompt, max_new_tokens, prefill=ACTION_PREFILL, temperature=temperature)
            previous_frame = frame
            pipe.send(('result', raw[:256]))
    except EOFError:
        pass
    except Exception as exc:
        pipe.send(('error', str(exc)[:512]))
    finally:
        pipe.close()


class Players:
    def __init__(self):
        self.processes = {}
        self.channels = {}
        self.random_warmup = 0
        self.warmup_rngs = {}

    def start(self, models, device, timeout, initial_frame, max_new_tokens, frames_per_decision, seed=None,
              random_warmup=0):
        self.random_warmup = random_warmup
        self.warmup_rngs = {
            slot: random.Random(f'{seed}:warmup:{slot}') if seed is not None else random.Random()
            for slot in models
        }
        context = multiprocessing.get_context('spawn')
        ov_cpu = device.upper() == 'CPU' and sum(
            not is_builtin_model(directory) and (Path(directory) / 'openvino_language_model.xml').is_file()
            for directory in models.values()
        ) > 1
        ov_threads = max(1, (os.cpu_count() or 2) // 2) if ov_cpu else None
        for slot, directory in models.items():
            opponent_is_bot = any(
                is_bot_model(other) for other_slot, other in models.items() if other_slot != slot
            )
            channel, child = context.Pipe()
            process = context.Process(target=worker, args=(child, directory, device, slot, initial_frame,
                                                           max_new_tokens, frames_per_decision, ov_threads, seed,
                                                           opponent_is_bot),
                                      daemon=True)
            process.start()
            child.close()
            self.channels[slot] = channel
            self.processes[slot] = process
        deadline = monotonic() + timeout
        for slot, channel in self.channels.items():
            if not channel.poll(max(0, deadline-monotonic())):
                raise TimeoutError(f'{slot} model startup exceeded {timeout}s')
            status, detail = channel.recv()
            if status != 'ready':
                raise RuntimeError(f'{slot} model startup: {detail}')

    def disable(self, slot):
        process = self.processes[slot]
        if process.is_alive():
            process.kill()
        self.channels.pop(slot).close()

    def decide(self, frame, state, timeout, last_applied=None, last_rewards=None):
        if state.get('step', 0) < self.random_warmup:
            decisions = {}
            for slot in self.processes:
                if slot not in self.channels:
                    decisions[slot] = dict(action=0, status='disabled', raw='', latency_ms=None)
                else:
                    choice = self.warmup_rngs[slot].randrange(18)
                    decisions[slot] = dict(action=choice, status='warmup',
                                           raw=json.dumps({'action': choice}), latency_ms=0.0)
            return decisions
        decisions = {slot: dict(action=0, status='disabled', raw='', latency_ms=None) for slot in self.processes}
        pending = {}
        for slot, channel in list(self.channels.items()):
            started = monotonic()
            try:
                private_state = dict(state)
                if last_applied and slot in last_applied:
                    private_state['last_applied'] = last_applied[slot]
                if last_rewards and slot in last_rewards:
                    private_state['last_reward'] = last_rewards[slot]
                channel.send((frame, private_state))
                pending[channel] = (slot, started)
            except (EOFError, OSError):
                decisions[slot]['status'] = 'crashed'
                self.disable(slot)
        while pending:
            deadline = min(start for _, start in pending.values()) + timeout
            ready = wait(list(pending), timeout=max(0, deadline-monotonic()))
            for channel, (slot, started) in list(pending.items()):
                elapsed = monotonic() - started
                item = decisions[slot]
                if channel in ready:
                    try:
                        status, raw = channel.recv()
                        item['raw'] = raw
                        if status != 'result':
                            raise OSError(raw)
                        item['action'] = action(raw)
                        item['status'] = 'ok'
                    except ValueError:
                        item['status'] = 'invalid'
                    except (EOFError, OSError):
                        item['status'] = 'error'
                        self.disable(slot)
                elif elapsed >= timeout:
                    item['status'] = 'timeout'
                    self.disable(slot)
                else:
                    continue
                item['latency_ms'] = round(elapsed*1000, 2)
                del pending[channel]
        return decisions

    def close(self):
        for slot in list(self.channels):
            self.disable(slot)
        for process in self.processes.values():
            process.join(5)