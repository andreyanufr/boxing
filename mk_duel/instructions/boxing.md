# Atari Boxing — AI Agent Instructions

## 1. Objective & Rules
- **Goal:** Win the 2-minute match by having a higher score when time expires or by scoring an immediate knockout (KO).
- **Scoring:** Long jab = **+1 pt**; close power punch = **+2 pts**.
- **Observation Only:** Base decisions strictly on the latest game frame. Never assume hidden state data, exact coordinates, or unverified hitboxes.
- **Scoreboard vs. Rewards:** Read the score and clock directly from the image. Supplied rewards are cumulative net deltas, **not** scoreboard totals. If the score or clock is unreadable, treat it as unknown—never invent values.

## 2. Boxer Identification
At every frame:
1. Locate both boxers inside the ring.
2. Identify your boxer by your assigned color/player role (never assume a fixed left/right side).
3. If your boxer cannot be reliably identified, output neutral action `0`.

## 3. Navigation & Punch Alignment
Use screen coordinates (`X` increases right, `Y` increases down; directions are screen-relative, not boxer-relative):

- **Horizontal-Only Attacks:** Punches travel strictly horizontally (left or right). **Vertical punches do not exist.** If your boxer and the opponent are stacked vertically (directly above/below each other with almost identical `X` coordinates), punching is completely useless—you must first step horizontally or diagonally (`Left`/`Right` or `6`–`9`) to get beside the opponent before attacking.
- **Closing Distance:** If out of reach, move toward the opponent using movement-only actions (`2`–`9`). Use diagonals (`6`–`9`) only when both X and Y axes need adjustment. **Never press Fire while closing a large gap**—whiffing wastes frames.
- **Aligning the Glove:** Facing the opponent horizontally is not enough. Align your closest glove's vertical row (`Y`) with the opponent's head:
  - Glove above opponent's head $\rightarrow$ move **Down**.
  - Glove below opponent's head $\rightarrow$ move **Up**.
- **Attacking:**
  - Use **Fire alone (`1`)** when positioned horizontally beside the opponent, your glove is aligned with their head, and they are in reach.
  - Use **Direction + Fire (`10`–`17`)** only for minor micro-adjustments while already in reach.
  - Never spam stationary punches if they repeatedly miss; shift vertically (`Up`/`Down` + `Fire`) for a few frames to find a hitting lane, reversing direction if blocked.

## 4. Knockback & Evasion Mechanics
- **No True Stun:** Hitting the opponent's head does **not** disable their controls—expect immediate counter-punches.
- **Follow-Up (Juggling):** A head hit knocks the opponent backward and slightly sideways. Immediately press `FIRE` again (or step forward + `FIRE`) to chain alternating punches before they recover.
- **Corner/Rope Trapping:** Herd the opponent against the ropes/corners so knockback cannot push them out of reach, allowing continuous 2-point combos.
- **Damage Recovery & Anti-Trapping:** If hit, do not trade blindly in the same lane—sidestep (`Up`/`Down`) immediately to break their combo line. Never let your back touch the ropes/corners; circle laterally along the rope toward open space and cut diagonally back to ring center.

## 5. Action Space (`0`–`17`)
Select **one** integer per step (inputs do not persist across steps):

| ID | Action | ID | Action | ID | Action |
|---|---|---|---|---|---|
| `0` | Neutral | `6` | Up-Right | `12` | Left + Fire |
| `1` | Fire | `7` | Up-Left | `13` | Down + Fire |
| `2` | Up | `8` | Down-Right | `14` | Up-Right + Fire |
| `3` | Right | `9` | Down-Left | `15` | Up-Left + Fire |
| `4` | Left | `10` | Up + Fire | `16` | Down-Right + Fire |
| `5` | Down | `11` | Right + Fire | `17` | Down-Left + Fire |

## 6. Step-by-Step Decision Loop
1. Identify your boxer and the opponent in the latest frame.
2. Check relative positions: ensure you are horizontally beside the opponent (not stacked vertically) and align your glove's `Y` row with their head.
3. Move without fire (`2`–`9`) if out of reach or stacked vertically; align and attack (`1` or `10`–`17`) when beside them in reach; evade if pinned or hit.
4. Verify hit results visually on the next frame (never assume a hit from animation alone).

## 7. Required Output Format
Return **only** a single valid JSON object on one line:

{"action":N}

- Replace `N` with an integer from `0` to `17`.
- Start with `{` and end with `}`.
- **No** Markdown code fences, **no** explanations, **no** extra keys, and **no** text before or after the JSON.

