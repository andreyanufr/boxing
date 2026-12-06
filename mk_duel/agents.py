import json
import multiprocessing
from multiprocessing.connection import wait
from pathlib import Path
from time import monotonic


RULES = Path(__file__).with_name('instructions')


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


def worker(pipe, directory, device, slot, initial_frame, max_new_tokens):
    try:
        from transformers import AutoProcessor
        from PIL import Image

        instructions = '\n'.join((RULES / file).read_text() for file in ('boxing.md', f'{slot}.md'))
        processor = AutoProcessor.from_pretrained(directory, local_files_only=True, trust_remote_code=False)
        model, input_device = load_model(directory, device)
        def generate(frame, prompt, limit):
            message = [{'role': 'user', 'content': [{'type': 'image', 'image': Image.fromarray(frame)},
                       {'type': 'text', 'text': prompt}]}]
            batch = processor.apply_chat_template(message, tokenize=True, enable_thinking=False,
                    add_generation_prompt=True, return_dict=True, return_tensors='pt')
            if input_device is not None:
                batch = batch.to(input_device)
            tokens = model.generate(**batch, max_new_tokens=limit, do_sample=False)
            prefix = 0 if getattr(model.config, 'is_encoder_decoder', False) else batch.input_ids.shape[1]
            return processor.decode(tokens[0, prefix:].tolist(), skip_special_tokens=True)

        budget = f'Each game step has a limited generation budget of at most {max_new_tokens} new tokens.'
        note = generate(initial_frame, instructions + '\n' + budget +
                        '\nPre-match planning only: the JSON rule applies during gameplay, not to this note. '
                        'Write a short practical reminder to yourself for choosing joystick inputs from future frames. '
                        'Use plain text; do not choose an action yet.', 96)
        pipe.send(('ready', ''))
        history = []
        while True:
            frame, state = pipe.recv()
            if 'last_applied' in state:
                history.append(state['last_applied'])
            prompt = (instructions + '\nYour pre-match reminder: ' + json.dumps(note) + '\nCurrent state: ' +
                      json.dumps(state) + '\nYour applied actions, oldest first: ' + json.dumps(history, separators=(',', ':')) +
                      '\n' + budget + ' Return only the required action JSON.')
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

    def start(self, models, device, timeout, initial_frame, max_new_tokens):
        context = multiprocessing.get_context('spawn')
        for slot, directory in models.items():
            channel, child = context.Pipe()
            process = context.Process(target=worker, args=(child, directory, device, slot, initial_frame,
                                                           max_new_tokens), daemon=True)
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