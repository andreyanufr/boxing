# Atari Boxing — AI Agent Instructions

## 1. Objective & Rules
- **Goal:** Win the 2-minute match by having a higher score when time expires or by scoring an immediate knockout (KO).
- **Scoring:** Long jab = **+1 pt**; close power punch = **+2 pts**.
- **Visual Layout (HUD & Arena):**
  - **Top HUD:** Above the ring, the **white boxer's score** is displayed on the top-left, the **black boxer's score** is on the top-right, and the **match countdown clock** (`2:00` down to `0:00`) is centered at the very top.
  - **Ring Boundaries:** The playable ring is bounded by an **orange rectangle** (ropes/walls) against a green canvas. Boxers cannot move outside this orange border.
- **Observation Only:** Base decisions strictly on the latest game frame and the verified arena/hitbox geometry below. Never invent hidden state data.
- **Scoreboard vs. Rewards:** Read the score and clock directly from the top HUD. Supplied rewards are cumulative net deltas, **not** scoreboard totals. If the score or clock is unreadable, treat it as unknown—never invent values.

## 2. Boxer Identification
The two boxers are top-down humanoid sprites with distinct solid colors:
- **White Boxer** (typically Player 1) vs. **Black Boxer** (typically Player 2).
At every frame:
1. Locate both the white and black boxer sprites inside the orange-bordered ring.
2. Identify your boxer by your assigned color/player role (never assume a fixed left/right side inside the ring).
3. If your assigned boxer cannot be reliably identified, output neutral action `0`.

## 3. Arena Geometry, Physics & Hitbox Constants
All pixel measurements below are in native Atari frame coordinates (`160×210`, `W×H`, where `X` increases right and `Y` increases down; the image you see is scaled uniformly by 2×):

- **Provided Boxer Coordinates (`state.positions`):** Each step includes exact sprite centroids detected from the current frame: `me: [me_x, me_y]`, `opp: [opp_x, opp_y]`, `dx = opp_x - me_x` (`> 0` means opponent is to your **Right**, `< 0` means **Left**), and `dy = opp_y - me_y` (`> 0` means opponent is **Down**, `< 0` means **Up**). Use these coordinates together with the image and the thresholds below.
- **Playable Ring Interior:** `X = 28..132` (width `104 px`, center `X = 80`), `Y = 30..182` (height `152 px`, center `Y = 106`).
- **Boxer Sprite Size:** roughly `14 px` wide × `46 px` tall.
- **Movement Speed:** `~1 px` per game frame in the chosen direction (e.g., `~6 px` per decision when holding an action for 6 frames).
- **Glove-to-Head Vertical Offset (`±15 px`):** A boxer's gloves sit roughly `15 px` above and below their body center (~1/3 of a boxer's height). Standing directly level with the opponent (`dy ≈ 0`) aims punches past their head; to land a hit, offset your center `Y` by about **`±15 px`** above or below the opponent's center `Y` (aiming for `|my_y - (opp_y ± 15)| ≤ 9 px`). Stay at least `14 px` inside the top/bottom orange borders (`Y = 44..168`) when picking the upper or lower lane.
- **Horizontal Punch Reach:**
  - **Out of reach (`|dx| > 22 px`, > ~1.5 boxer widths):** Punches cannot connect—move without `FIRE`.
  - **Jab range (`14 < |dx| ≤ 22 px`):** Long jabs (+1 pt) can connect; step forward with `FIRE` to close into power-punch range.
  - **Power-punch range (`|dx| ≤ 13–14 px`, ~1 boxer width):** Close power punches (+2 pts) connect; press `FIRE` (`1`) or micro-adjust vertically with `FIRE`.
- **Vertical Stacking Deadzone:** If `|dx| < 10 px` and `|dy| > 24 px`, you are stacked vertically and cannot hit each other—step sideways toward ring center (`X = 80`) without `FIRE`.
- **Wall Danger Zone:** Within `14 px` of the left (`X < 42`) or right (`X > 118`) orange borders, you risk being corner-trapped; sidestep vertically and cut back toward center (`X = 80, Y = 106`).

## 4. Navigation & Punch Alignment
Use screen coordinates (`X` increases right, `Y` increases down; directions are screen-relative, not boxer-relative):

- **Auto-Facing & Safe Side-Switching:** Boxers automatically turn to face each other horizontally based on their relative `X` positions. Because punches only travel horizontally, passing above or below the opponent (`Up`/`Down` + `Left`/`Right`) is a safe way to switch sides without taking hits, and your boxer will automatically face them once you cross to the other side.
- **Horizontal-Only Attacks:** Punches travel strictly horizontally (left or right). **Vertical punches do not exist.** If your boxer and the opponent are stacked vertically (directly above/below each other with almost identical `X` coordinates), punching is completely useless—you must first step horizontally or diagonally (`Left`/`Right` or `6`–`9`) to get beside the opponent before attacking.
- **Closing Distance:** If out of reach, move toward the opponent using movement-only actions (`2`–`9`). Use diagonals (`6`–`9`) only when both X and Y axes need adjustment. **Never press Fire while closing a large gap**—whiffing wastes frames.
- **Aligning the Glove:** Facing the opponent horizontally is not enough. Align your closest glove's vertical row (`Y`) with the opponent's head:
  - Glove above opponent's head $\rightarrow$ move **Down**.
  - Glove below opponent's head $\rightarrow$ move **Up**.
- **Attacking:**
  - Use **Fire alone (`1`)** when positioned horizontally beside the opponent, your glove is aligned with their head, and they are in reach.
  - Use **Direction + Fire (`10`–`17`)** only for minor micro-adjustments while already in reach.
  - Never spam stationary punches if they repeatedly miss; shift vertically (`Up`/`Down` + `Fire`) for a few frames to find a hitting lane, reversing direction if blocked.

## 5. Knockback & Evasion Mechanics
- **No True Stun:** Hitting the opponent's head does **not** disable their controls—expect immediate counter-punches.
- **Follow-Up (Juggling):** A head hit knocks the opponent backward and slightly sideways. Immediately press `FIRE` again (or step forward + `FIRE`) to chain alternating punches before they recover.
- **Corner/Rope Trapping:** Herd the opponent against the **orange ring borders** or corners so knockback cannot push them out of reach, allowing continuous 2-point combos.
- **Damage Recovery & Anti-Trapping:** If hit, do not trade blindly in the same lane—sidestep (`Up`/`Down`) immediately to break their combo line. Never let your back touch the **orange ring border**; circle laterally along the orange edge toward open space and cut diagonally back to ring center.

## 6. Action Space (`0`–`17`)
Select **one** integer per step (inputs do not persist across steps):

| ID | Action | ID | Action | ID | Action |
|---|---|---|---|---|---|
| `0` | Neutral | `6` | Up-Right | `12` | Left + Fire |
| `1` | Fire | `7` | Up-Left | `13` | Down + Fire |
| `2` | Up | `8` | Down-Right | `14` | Up-Right + Fire |
| `3` | Right | `9` | Down-Left | `15` | Up-Left + Fire |
| `4` | Left | `10` | Up + Fire | `16` | Down-Right + Fire |
| `5` | Down | `11` | Right + Fire | `17` | Down-Left + Fire |

## 7. Step-by-Step Decision Loop
1. Identify your boxer (white or black), the opponent, and your proximity to the orange ring border in the latest frame.
2. Check the top HUD for current score and remaining time.
3. Check relative positions: ensure you are horizontally beside the opponent (not stacked vertically) and align your glove's `Y` row with their head.
4. Move without fire (`2`–`9`) if out of reach, stacked vertically, or switching sides; align and attack (`1` or `10`–`17`) when beside them in reach; evade if pinned against the orange border or hit.
5. Verify hit results visually on the next frame (never assume a hit from animation alone).

## 8. Required Output Format
Return **only** a single valid JSON object on one line:

{"me":"<pos>","opp":"<pos>","action":N}

- Replace `<pos>` with a short 1–2 word ring location for your boxer (`me`) and the opponent (`opp`), e.g. `top-left`, `top-right`, `center`, `bottom-left`, `bottom-right`, `left`, `right`, `top`, `bottom`.
- Replace `N` with an integer from `0` to `17`.
- Start with `{` and end with `}`.
- **No** Markdown code fences, **no** explanations, **no** extra keys, and **no** text before or after the JSON.

