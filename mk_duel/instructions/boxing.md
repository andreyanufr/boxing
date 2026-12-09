# Atari Boxing — AI Agent Instructions

## 1. Objective & Rules
- **Goal:** Win the 2-minute match by having a higher score when time expires or by scoring an immediate knockout (KO).
- **Scoring:** Long jab = **+1 pt**; close power punch = **+2 pts**.
- **Visual Layout (HUD & Arena):**
  - **Top HUD:** Above the ring, the **white boxer's score** is displayed on the top-left, the **black boxer's score** is on the top-right, and the **match countdown clock** (`2:00` down to `0:00`) is centered at the very top.
  - **Ring Boundaries:** The playable ring is bounded by an **orange rectangle** (ropes/walls) against a green canvas. Boxers cannot move outside this orange border.
- **Observation Only:** Base decisions strictly on the latest game frame. Never assume hidden state data, exact coordinates, or unverified hitboxes.
- **Scoreboard vs. Rewards:** Read the score and clock directly from the top HUD. Supplied rewards are cumulative net deltas, **not** scoreboard totals. If the score or clock is unreadable, treat it as unknown—never invent values.

## 2. Boxer Identification
The two boxers are top-down humanoid sprites with distinct solid colors:
- **White Boxer** (typically Player 1) vs. **Black Boxer** (typically Player 2).
- **Sprite Anatomy (Head & Gloves):** Each boxer has a central **head** with two **gloves** positioned symmetrically directly **above** and **below** the head (offset vertically from the head's center). The line between the head and both gloves is **always vertical**—boxers never rotate their shoulders vertically; they only face left or right horizontally, with their gloves extending horizontally forward from that vertical line when punching.
At every frame:
1. Locate both the white and black boxer sprites inside the orange-bordered ring.
2. Identify your boxer by your assigned color/player role (never assume a fixed left/right side inside the ring).
3. If your assigned boxer cannot be reliably identified, output neutral action `0`.

## 3. Navigation & Punch Alignment
Use screen coordinates (`X` increases right, `Y` increases down; directions are screen-relative, not boxer-relative):

- **Auto-Facing & Safe Side-Switching:** Boxers automatically turn to face each other horizontally based on their relative `X` positions. Because punches only travel horizontally, passing above or below the opponent (`Up`/`Down` + `Left`/`Right`) is a safe way to switch sides without taking hits, and your boxer will automatically face them once you cross to the other side.
- **Horizontal-Only Attacks:** Punches travel strictly horizontally (left or right). **Vertical punches do not exist.** If your boxer and the opponent are stacked vertically (directly above/below each other with almost identical `X` coordinates), punching is completely useless—you must first step horizontally or diagonally (`Left`/`Right` or `6`–`9`) to get beside the opponent before attacking.
- **Closing Distance:** If out of reach, move toward the opponent using movement-only actions (`2`–`9`). Use diagonals (`6`–`9`) only when both X and Y axes need adjustment. **Never press Fire while closing a large gap**—whiffing wastes frames.
- **Aligning the Glove:** Facing the opponent horizontally is not enough. Because your gloves sit directly **above** and **below** your head along a fixed vertical line, your own head must be offset vertically (either slightly above or slightly below the opponent's head) so that one of your gloves lines up horizontally with the opponent's head (`Y` row):
  - Glove above opponent's head $\rightarrow$ move **Down**.
  - Glove below opponent's head $\rightarrow$ move **Up**.
- **Attacking:**
  - Use **Fire alone (`1`)** when positioned horizontally beside the opponent, your glove is aligned with their head, and they are in reach.
  - Use **Direction + Fire (`10`–`17`)** only for minor micro-adjustments while already in reach.
  - Never spam stationary punches if they repeatedly miss; shift vertically (`Up`/`Down` + `Fire`) for a few frames to find a hitting lane, reversing direction if blocked.

## 4. Knockback & Evasion Mechanics
- **No True Stun:** Hitting the opponent's head does **not** disable their controls—expect immediate counter-punches.
- **Follow-Up (Juggling):** A head hit knocks the opponent backward and slightly sideways. Immediately press `FIRE` again (or step forward + `FIRE`) to chain alternating punches before they recover.
- **Corner/Rope Trapping:** Herd the opponent against the **orange ring borders** or corners so knockback cannot push them out of reach, allowing continuous 2-point combos.
- **Damage Recovery & Anti-Trapping:** If you were just hit (`last_reward < 0`) or your back is near an **orange ring border**, **immediately stop repeating your previous action and stop pressing Fire**:
  - **Never push into the orange border** (e.g., do not press `Right` or `Right + Fire` when pinned on the right edge, or `Left` / `Left + Fire` on the left edge).
  - **Never just move up and down along the edge**—pacing vertically against a border keeps you trapped so the opponent can hit you repeatedly in every edge and corner position.
  - **Escape diagonally toward the ring center:** Use a movement-only diagonal (`6`–`9`) angled **away from the border and around the opponent** (e.g., `Up-Left` `7` or `Down-Left` `9` from the right border; `Up-Right` `6` or `Down-Right` `8` from the left border) to break out into open space before re-engaging.

## 5. Action Space (`0`–`17`)
Select **one** integer per step (inputs do not persist across steps). Note that it is sometimes better to move diagonally (`6`–`9`, or `14`–`17` while attacking) to adjust both horizontal and vertical positions simultaneously, close distance faster, or evade while repositioning.

| ID | Action |
|---|---|
| `0` | Neutral |
| `1` | Fire |
| `2` | Up |
| `3` | Right |
| `4` | Left |
| `5` | Down |
| `6` | Up-Right |
| `7` | Up-Left |
| `8` | Down-Right |
| `9` | Down-Left |
| `10` | Up + Fire |
| `11` | Right + Fire |
| `12` | Left + Fire |
| `13` | Down + Fire |
| `14` | Up-Right + Fire |
| `15` | Up-Left + Fire |
| `16` | Down-Right + Fire |
| `17` | Down-Left + Fire |

## 6. Step-by-Step Decision Loop
1. Identify your boxer (white or black), the opponent, and your proximity to the orange ring border in the latest frame.
2. Check the top HUD for current score and remaining time.
3. Check relative positions: ensure you are horizontally beside the opponent (not stacked vertically) and align your glove's `Y` row with their head.
4. Move without fire (`2`–`9`) if out of reach, stacked vertically, or switching sides—it is sometimes better to move diagonally (`6`–`9`), especially when the boxers are far apart so you close distance toward the center of the ring; align and attack (`1` or `10`–`17`) when beside them in reach; if pinned against an orange border or hit (`last_reward < 0`), do not pace up and down along the edge or push into the wall—immediately escape diagonally (`6`–`9`) away from the border toward the ring center without pressing Fire.
5. Verify hit results visually on the next frame (never assume a hit from animation alone).

## 7. Required Output Format
Return **only** a single valid JSON object on one line:

{"me":"<pos>","opp":"<pos>","action":N}

- Replace `<pos>` with a short 1–2 word ring location for your boxer (`me`) and the opponent (`opp`), e.g. `top-left`, `top-right`, `center`, `bottom-left`, `bottom-right`, `left`, `right`, `top`, `bottom`.
- Replace `N` with an integer from `0` to `17`.
- Start with `{` and end with `}`.
- **No** Markdown code fences, **no** explanations, **no** extra keys, and **no** text before or after the JSON.

