import json
import multiprocessing
from multiprocessing.connection import wait
from pathlib import Path
from time import monotonic


RULES = Path(__file__).with_name('instructions')
IMAGE_SCALE = 3
# Boxing throws a punch only on a new FIRE press, so fire actions are released after the press frames.
RELEASE = {1: 0, **{fire: fire - 8 for fire in range(10, 18)}}


def press_frames(frames_per_decision):
    return max(1, frames_per_decision // 2)


def action(raw):
    value = json.loads(raw, object_pairs_hook=tuple)
    if not isinstance(value, tuple) or len(value) != 1 or value[0][0] != 'action':
        raise ValueError('expected exactly one action field')
    number = value[0][1]
    if type(number) is not int or not 0 <= number < 18:
        raise ValueError('expected an action integer from 0 to 17')
    return number


def load_model(directory, device):
    options = dict(local_files_only=True, trust_remote_code=False)
    if (Path(directory) / 'openvino_language_model.xml').is_file():
        from optimum.intel.openvino import OVModelForVisualCausalLM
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
        self.length = self.position = 0
        self.pending = []

    def reply(self, batch, limit):
        import torch

        ids = batch.input_ids
        device = ids.device
        types = batch.mm_token_type_ids
        if self.cache is not None:
            boundary = self.pending + self.tokenizer.encode('<|im_end|>\n', add_special_tokens=False)
            prefix = ids.new_tensor([boundary])
            ids = torch.cat((prefix, ids), dim=1)
            types = torch.cat((torch.zeros_like(prefix), types), dim=1)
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
                token = int(result.logits[0, -1].argmax())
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
        return self.tokenizer.decode(output, skip_special_tokens=True)


def worker(pipe, directory, device, slot, initial_frame, max_new_tokens, frames_per_decision):
    try:
        from transformers import AutoProcessor
        from PIL import Image

        instructions = '\n'.join((RULES / file).read_text() for file in ('boxing.md', f'{slot}.md'))
        instructions += (f'\nEach action you choose is held for {frames_per_decision} consecutive game frames '
                         f'(about {frames_per_decision/60:.2f} s at 60 frames per second) before you see the next image. '
                         f'Your boxer moves about 1 pixel per frame in the chosen direction. '
                         f'An action with FIRE presses fire for the first {press_frames(frames_per_decision)} frames '
                         'and then releases it, so every FIRE action throws one fresh punch.')
        processor = AutoProcessor.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
        model, input_device = load_model(directory, device)
        turns = QwenTurns(model, processor) if model.config.model_type == 'qwen3_5' else None
        def generate(frame, prompt, limit):
            image = Image.fromarray(frame)
            image = image.resize((image.width*IMAGE_SCALE, image.height*IMAGE_SCALE), Image.Resampling.NEAREST)
            message = [{'role': 'user', 'content': [{'type': 'image', 'image': image},
                       {'type': 'text', 'text': prompt}]}]
            batch = processor.apply_chat_template(message, tokenize=True, enable_thinking=False,
                    add_generation_prompt=True, return_dict=True, return_tensors='pt')
            if input_device is not None:
                batch = batch.to(input_device)
            if turns is not None:
                return turns.reply(batch, limit)
            tokens = model.generate(**batch, max_new_tokens=limit, do_sample=False)
            prefix = 0 if getattr(model.config, 'is_encoder_decoder', False) else batch.input_ids.shape[1]
            return processor.decode(tokens[0, prefix:].tolist(), skip_special_tokens=True)

        budget = f'Each game step has a limited generation budget of at most {max_new_tokens} new tokens.'
        note = generate(initial_frame, instructions + '\n' + budget +
                        '\nPre-match planning only: the JSON rule applies during gameplay, not to this note. '
                        'Write a short practical reminder to yourself for choosing joystick inputs from future frames. '
                        'Use plain text; do not choose an action yet.', 256)
        print(note)
        pipe.send(('ready', ''))
        history = []
        previous_return = 0
        unproductive = 0
        while True:
            frame, state = pipe.recv()
            if 'last_applied' in state:
                applied = state['last_applied']
                current_return = state['returns'][slot]
                if current_return != previous_return:
                    unproductive = 0
                elif history and history[-1] == applied:
                    unproductive += 1
                else:
                    unproductive = 1
                history.append(applied)
                previous_return = current_return
            prompt = ('Current state: ' + json.dumps(state) + '\n' + budget + ' Return only the required action JSON.')
            if unproductive >= 60:
                prompt = (f'Input {applied} repeated for {unproductive} steps without a score change. Re-check the image: '
                          'if the opponent is out of reach, keep closing the distance without FIRE; '
                          'if within reach, move up or down with FIRE to try another glove row.\n' + prompt)
            raw = generate(frame, prompt, max_new_tokens) if turns is not None else None
            if raw is None:
                if turns is not None:
                    turns.reset()
                prompt = (instructions + '\nYour pre-match reminder: ' + json.dumps(note) +
                          '\nYour applied actions, oldest first: ' + json.dumps(history, separators=(',', ':')) + '\n' + prompt)
                raw = generate(frame, prompt, max_new_tokens)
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

    def start(self, models, device, timeout, initial_frame, max_new_tokens, frames_per_decision):
        context = multiprocessing.get_context('spawn')
        for slot, directory in models.items():
            channel, child = context.Pipe()
            process = context.Process(target=worker, args=(child, directory, device, slot, initial_frame,
                                                           max_new_tokens, frames_per_decision), daemon=True)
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

    def decide(self, frame, state, timeout, last_applied=None):
        decisions = {slot: dict(action=0, status='disabled', raw='', latency_ms=None) for slot in self.processes}
        pending = {}
        for slot, channel in list(self.channels.items()):
            started = monotonic()
            try:
                private_state = dict(state, last_applied=last_applied[slot]) if last_applied and slot in last_applied else state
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
                if elapsed >= timeout:
                    item['status'] = 'timeout'
                    self.disable(slot)
                elif channel in ready:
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