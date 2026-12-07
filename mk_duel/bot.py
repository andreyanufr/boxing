"""Simple rule-based fighting bot for PettingZoo Atari Boxing."""

import numpy as np

# Playable interior inside the orange ring border (frame shape: 210x160x3).
RING_X0, RING_X1 = 28, 132
RING_Y0, RING_Y1 = 30, 182
RING_CX = (RING_X0 + RING_X1) / 2
RING_CY = (RING_Y0 + RING_Y1) / 2
# A boxer's gloves sit above and below their head (~15 px from sprite centroid).
GLOVE_OFFSET_Y = 15.0

MOVE_ACTION = {
    (0, 0): 0,
    (0, -1): 2,
    (1, 0): 3,
    (-1, 0): 4,
    (0, 1): 5,
    (1, -1): 6,
    (-1, -1): 7,
    (1, 1): 8,
    (-1, 1): 9,
}


def locate_boxers(frame):
    """Return ((white_x, white_y), (black_x, black_y)) centroids in frame coordinates."""
    ring = frame[RING_Y0:RING_Y1, RING_X0:RING_X1]
    white_mask = (ring[:, :, 0] > 180) & (ring[:, :, 1] > 180) & (ring[:, :, 2] > 180)
    black_mask = (ring[:, :, 0] < 20) & (ring[:, :, 1] < 20) & (ring[:, :, 2] < 20)

    def centroid(mask):
        ys, xs = np.where(mask)
        if xs.size == 0:
            return None
        return float(xs.mean() + RING_X0), float(ys.mean() + RING_Y0)

    return centroid(white_mask), centroid(black_mask)


def direction_action(dx, dy, fire=False):
    base = MOVE_ACTION[(dx, dy)]
    if not fire:
        return base
    return 1 if base == 0 else base + 8


class BoxingBot:
    """Rule-based Atari Boxing fighter using sprite centroids and simple combat heuristics."""

    def __init__(self, slot):
        self.slot = slot
        self.whiff_steps = 0
        self.lane = -1 if slot == 'first_0' else 1

    def _target_y(self, oy):
        # Choose upper (-1) or lower (+1) glove lane, staying inside the ring.
        top_y = oy - GLOVE_OFFSET_Y
        bot_y = oy + GLOVE_OFFSET_Y
        if top_y < RING_Y0 + 14:
            self.lane = 1
        elif bot_y > RING_Y1 - 14:
            self.lane = -1
        return oy + self.lane * GLOVE_OFFSET_Y

    def decide(self, frame, state=None):
        state = state or {}
        white, black = locate_boxers(frame)
        me, opp = (white, black) if self.slot == 'first_0' else (black, white)
        if me is None or opp is None:
            return 0

        mx, my = me
        ox, oy = opp
        dx = ox - mx
        dy = oy - my
        adx = abs(dx)
        ady = abs(dy)

        last_reward = state.get('last_reward', 0)
        if last_reward > 0:
            self.whiff_steps = 0
        else:
            self.whiff_steps += 1

        # 1. If we just got hit, sidestep away from the wall and flip attack lane.
        if last_reward < 0:
            self.lane = -self.lane
            dodge_y = 1 if my < RING_CY else -1
            dodge_x = 0
            if mx < RING_X0 + 14:
                dodge_x = 1
            elif mx > RING_X1 - 14:
                dodge_x = -1
            return direction_action(dodge_x, dodge_y, fire=False)

        # 2. Avoid vertical stacking (punches only travel horizontally).
        if adx < 10 and ady > 24:
            step_x = 1 if mx < RING_CX else -1
            step_y = 1 if dy > 0 else -1
            return direction_action(step_x, step_y, fire=False)

        # Flip glove lane if we've been whiffing in range.
        if self.whiff_steps > 0 and self.whiff_steps % 6 == 0 and adx <= 24:
            self.lane = -self.lane

        target_y = self._target_y(oy)
        err_y = target_y - my

        # 3. Close distance without wasting frames on whiffs when out of reach.
        if adx > 22 or abs(err_y) > 9:
            step_x = 0
            if adx > 15:
                step_x = 1 if dx > 0 else -1
            step_y = 0
            if abs(err_y) > 3:
                step_y = 1 if err_y > 0 else -1
            return direction_action(step_x, step_y, fire=False)

        # 4. In punch range with glove aligned to opponent's head: attack and press forward.
        step_x = (1 if dx > 0 else -1) if adx > 13 else 0
        step_y = (1 if err_y > 0 else -1) if abs(err_y) > 3 else 0
        return direction_action(step_x, step_y, fire=True)
