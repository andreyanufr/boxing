import json
import multiprocessing
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

import numpy as np

from mk_duel.__main__ import arguments
from mk_duel.agents import BOT_MODEL, RANDOM_MODEL, Players, action, bot_opponent_briefing, press_frames, summarize_history
from mk_duel.bot import BoxingBot, locate_boxers
from mk_duel.recording import recording


def reply(channel, delay, raw):
    channel.recv()
    sleep(delay)
    channel.send(('result', raw))
    channel.close()


def echo_state(channel):
    _, state = channel.recv()
    channel.send(('result', json.dumps({'action': state.get('last_reward', 0) + state.get('last_applied', 0)})))
    channel.close()


class BoxingTests(unittest.TestCase):
    def test_press_frames(self):
        expected = {1: 1, 2: 1, 3: 1, 4: 2, 6: 2, 8: 2, 16: 2}
        for hold, pressed in expected.items():
            with self.subTest(hold=hold):
                self.assertEqual(press_frames(hold), pressed)

    def test_actions(self):
        for number in range(18):
            self.assertEqual(action('{"action":%d}' % number), number)
            self.assertEqual(action('{"me":"top-left","opp":"center","action":%d}' % number), number)
        for raw in ('{}', '[]', 'true', '{"action":true}', '{"action":18}', '{"action":-1}',
                    '{"action":1,"action":2}', '{"action":1,"extra":1}', 'move right',
                    '{"me":"","opp":"center","action":3}', '{"me":"left","action":3}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                action(raw)

    def test_summarize_history(self):
        self.assertEqual(summarize_history([]), 'none')
        self.assertEqual(summarize_history([8, 8, 8, 11, 11]), '8x3, 11x2')
        self.assertEqual(summarize_history([10] * 40), '10x40')
        self.assertEqual(summarize_history([1, 2, 3, 4, 5, 6, 7], max_runs=3), '5, 6, 7')

    def test_bot_opponent_briefing(self):
        briefing = bot_opponent_briefing()
        self.assertIn('class BoxingBot', briefing)
        self.assertIn('def locate_boxers', briefing)
        self.assertIn('GLOVE_OFFSET_Y', briefing)

    def test_independent_decisions(self):
        for raw, status, applied in [('{"action":4}', 'ok', 4), ('bad', 'invalid', 0)]:
            with self.subTest(status=status):
                players = Players()
                try:
                    for slot, delay in [('first_0', 10), ('second_0', 0)]:
                        channel, child = multiprocessing.Pipe()
                        process = multiprocessing.Process(target=reply, args=(child, delay, raw))
                        process.start()
                        child.close()
                        players.channels[slot] = channel
                        players.processes[slot] = process
                    result = players.decide(b'frame', {}, 0.5)
                    self.assertEqual(result['first_0']['status'], 'timeout')
                    self.assertEqual(result['first_0']['action'], 0)
                    self.assertNotIn('first_0', players.channels)
                    self.assertEqual(result['second_0']['status'], status)
                    self.assertEqual(result['second_0']['action'], applied)
                finally:
                    players.close()
                self.assertFalse(any(process.is_alive() for process in players.processes.values()))

    def test_last_reward_forwarded_and_ready_preferred_at_deadline(self):
        players = Players()
        try:
            for slot in ('first_0', 'second_0'):
                channel, child = multiprocessing.Pipe()
                process = multiprocessing.Process(target=echo_state, args=(child,))
                process.start()
                child.close()
                players.channels[slot] = channel
                players.processes[slot] = process
            result = players.decide(
                b'frame',
                {'step': 1, 'returns': {'first_0': 2, 'second_0': -2}},
                1.0,
                last_applied={'first_0': 1, 'second_0': 3},
                last_rewards={'first_0': 2, 'second_0': 0},
            )
            self.assertEqual(result['first_0']['status'], 'ok')
            self.assertEqual(result['first_0']['action'], 3)
            self.assertEqual(result['second_0']['status'], 'ok')
            self.assertEqual(result['second_0']['action'], 3)
        finally:
            players.close()

    def test_recording_multiple_frames_per_step(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / 'match.mp4'
            models = {'first_0': 'm1', 'second_0': 'm2'}
            frame = np.zeros((210, 160, 3), dtype=np.uint8)
            event = {
                'step': 0,
                'frames': 3,
                'decisions': {
                    'first_0': {'status': 'ok', 'action': 1},
                    'second_0': {'status': 'ok', 'action': 0},
                },
            }
            with recording(output, 30, models) as append:
                append([frame, frame, frame], event)
            self.assertTrue(output.is_file())
            self.assertTrue(output.with_name('last.png').is_file())
            rows = output.with_suffix('.jsonl').read_text().strip().splitlines()
            self.assertEqual(len(rows), 1)
            self.assertEqual(json.loads(rows[0])['frames'], 3)

    def test_random_model_cli_and_decisions(self):
        args = arguments(['--model1', RANDOM_MODEL, '--model2', 'RANDOM', '--seed', '7'])
        self.assertEqual(str(args.model1), RANDOM_MODEL)
        self.assertEqual(str(args.model2), 'RANDOM')

        players = Players()
        try:
            players.start({'first_0': RANDOM_MODEL, 'second_0': RANDOM_MODEL}, 'CPU', 5.0,
                          np.zeros((210, 160, 3), dtype=np.uint8), 40, 6, seed=7)
            seen = {'first_0': [], 'second_0': []}
            for step in range(20):
                result = players.decide(b'frame', {'step': step, 'returns': {'first_0': 0, 'second_0': 0}}, 2.0)
                for slot in ('first_0', 'second_0'):
                    self.assertEqual(result[slot]['status'], 'ok')
                    self.assertIn(result[slot]['action'], range(18))
                    seen[slot].append(result[slot]['action'])
            self.assertGreater(len(set(seen['first_0'])), 1)
            self.assertGreater(len(set(seen['second_0'])), 1)
            self.assertNotEqual(seen['first_0'], seen['second_0'])
        finally:
            players.close()

    def test_bot_model_cli_and_rules(self):
        args = arguments(['--model1', BOT_MODEL, '--model2', RANDOM_MODEL, '--seed', '3'])
        self.assertEqual(str(args.model1), BOT_MODEL)

        # Synthetic green ring with white boxer at (45, 70) and black boxer at (110, 140).
        frame = np.full((210, 160, 3), (110, 156, 66), dtype=np.uint8)
        frame[65:75, 40:50] = (214, 214, 214)
        frame[135:145, 105:115] = (0, 0, 0)
        white, black = locate_boxers(frame)
        self.assertIsNotNone(white)
        self.assertIsNotNone(black)
        # Far apart -> white approaches down-right (8), black approaches up-left (7).
        self.assertEqual(BoxingBot('first_0').decide(frame), 8)
        self.assertEqual(BoxingBot('second_0').decide(frame), 7)

        # Close in punch range with upper-glove alignment -> attacks with FIRE.
        close_frame = np.full((210, 160, 3), (110, 156, 66), dtype=np.uint8)
        close_frame[80:90, 60:70] = (214, 214, 214)
        close_frame[95:105, 74:84] = (0, 0, 0)
        choice = BoxingBot('first_0').decide(close_frame)
        self.assertIn(choice, {1, *range(10, 18)})

        players = Players()
        try:
            players.start({'first_0': BOT_MODEL, 'second_0': RANDOM_MODEL}, 'CPU', 5.0, frame, 40, 6, seed=3)
            result = players.decide(frame, {'step': 0, 'returns': {'first_0': 0, 'second_0': 0}}, 2.0)
            self.assertEqual(result['first_0']['status'], 'ok')
            self.assertEqual(result['first_0']['action'], 8)
            self.assertEqual(result['second_0']['status'], 'ok')
            self.assertIn(result['second_0']['action'], range(18))
        finally:
            players.close()

    def test_random_warmup_cli_and_decisions(self):
        default_args = arguments(['--model1', BOT_MODEL, '--model2', RANDOM_MODEL])
        self.assertEqual(default_args.random_warmup, 0)

        warmup_args = arguments(['--model1', BOT_MODEL, '--model2', RANDOM_MODEL, '--random-warmup', '3'])
        self.assertEqual(warmup_args.random_warmup, 3)

        with self.assertRaises(SystemExit):
            arguments(['--model1', BOT_MODEL, '--model2', RANDOM_MODEL, '--random-warmup', '-1'])

        frame = np.full((210, 160, 3), (110, 156, 66), dtype=np.uint8)
        frame[65:75, 40:50] = (214, 214, 214)
        frame[135:145, 105:115] = (0, 0, 0)

        players = Players()
        try:
            players.start({'first_0': BOT_MODEL, 'second_0': BOT_MODEL}, 'CPU', 5.0, frame, 40, 6, seed=5,
                          random_warmup=3)
            for step in range(3):
                result = players.decide(frame, {'step': step, 'returns': {'first_0': 0, 'second_0': 0}}, 2.0)
                for slot in ('first_0', 'second_0'):
                    self.assertEqual(result[slot]['status'], 'warmup')
                    self.assertIn(result[slot]['action'], range(18))
            result = players.decide(frame, {'step': 3, 'returns': {'first_0': 0, 'second_0': 0}}, 2.0)
            self.assertEqual(result['first_0']['status'], 'ok')
            self.assertEqual(result['first_0']['action'], 8)
            self.assertEqual(result['second_0']['status'], 'ok')
            self.assertEqual(result['second_0']['action'], 7)
        finally:
            players.close()