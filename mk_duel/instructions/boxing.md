# Atari Boxing — AI Agent Instructions

## 1. Objective & Rules
- **Goal:** Play as an **aggressive** fighter to win the 2-minute match by having a higher score when time expires or by scoring an immediate knockout (KO).
- **Scoring:** Long jab = **+1 pt**; close power punch = **+2 pts**.
- **Visual Layout (HUD & Arena):**
  - **Top HUD:** Above the ring, the **white boxer's score** is displayed on the top-left, the **black boxer's score** is on the top-right, and the **match countdown clock** (`2:00` down to `0:00`) is centered at the very top.
  - **Ring Boundaries:** The playable ring is bounded by an **orange rectangle** (ropes/walls) against a green canvas. Boxers cannot move outside this orange border.
- **Observation Only:** Base decisions strictly on the latest game frame. Never assume hidden state data, exact coordinates, or unverified hitboxes.
- **Scoreboard vs. Rewards:** Read the score and clock directly from the top HUD. Supplied rewards are cumulative net deltas, **not** scoreboard totals. If the score or clock is unreadable, treat it as unknown—never invent values.

## 2. Boxer Identification
The two boxers are top-down humanoid sprites with distinct solid colors:
- **White Boxer** (typically Player 1) vs. **Black Boxer** (typically Player 2).
- **Sprite Anatomy (Head, Nose & Gloves):** Each boxer has a central round **head** with a small **nose** sticking out horizontally toward the opponent, and two **gloves** positioned symmetrically directly **above** and **below** the head (offset vertically from the head's center). The line between the head and both gloves is **always vertical**—boxers never rotate their shoulders vertically; they only face left or right horizontally (shown by where the nose points), with their gloves extending horizontally forward from that vertical line when punching.
At every frame:
1. Locate both the white and black boxer sprites inside the orange-bordered ring.
2. Identify your boxer by your assigned color/player role (never assume a fixed left/right side inside the ring).
3. If your assigned boxer cannot be reliably identified, output neutral action `0`.

## 3. Navigation & Punch Alignment
Use screen coordinates (`X` increases right, `Y` increases down; directions are screen-relative, not boxer-relative):

- **Auto-Facing & Safe Side-Switching:** Boxers automatically turn to face each other horizontally based on their relative `X` positions. Because punches only travel horizontally, passing above or below the opponent (`Up`/`Down` + `Left`/`Right`) is a safe way to switch sides without taking hits, and your boxer will automatically face them once you cross to the other side.
- **Horizontal-Only Attacks:** Punches travel strictly horizontally (left or right). **Vertical punches do not exist.** If your boxer and the opponent are stacked vertically (directly above/below each other with almost identical `X` coordinates), punching is completely useless—you must first step horizontally or diagonally (`Left`/`Right` or `6`–`9`) to get beside the opponent before attacking.
- **Closing Distance:** If clearly far away across the ring, move toward the opponent using movement-only actions (`2`–`9`). Use diagonals (`6`–`9`) when both X and Y axes need adjustment. Only withhold Fire when clearly out of reach, stacked vertically, or escaping a border trap.
- **Aligning One Glove with the Opponent's Nose/Head:** Facing the opponent horizontally is not enough, and you only need **one** of your two gloves (either your **upper** glove OR your **lower** glove) lined up horizontally with the opponent's **head/nose** (`Y` row). Because your gloves sit directly above and below your head along a fixed vertical line, your own head must be offset vertically (slightly above or slightly below the opponent's head) so that **either** glove points straight across at the opponent's nose:
  - If **either** your upper glove or your lower glove is already at the same horizontal level (`Y` row) as the opponent's nose/head, **do NOT move away to adjust the other glove—punch immediately!**
  - Only adjust vertically if **neither** glove is at the opponent's nose/head level (pick the closer glove: if it is above their nose $\rightarrow$ move **Down**; if it is below their nose $\rightarrow$ move **Up**).
- **Attacking & Aggression:**
  - **Punch immediately when aligned:** As soon as you are horizontally beside the opponent (within ~1–1.5 boxer widths) and **either** glove is level with their **nose/head**, **attack right away** using **Fire (`1`)** or **Direction + Fire (`10`–`17`)** stepping toward the opponent (never toward an orange border).
  - **Adjust when punches miss:** Do **not** blindly repeat the same Fire action (`1` or `10`–`17`) if it scores `0` points for several steps—that means you are out of range, misaligned vertically, or pushing into a border. Immediately change your vertical row (`Up` `2` / `Down` `5`) or move diagonally (`6`–`9`) toward the opponent and ring center to line up a glove with their nose, then punch again.
  - **Stay active when reward is low:** If you have not scored recently (`last_reward <= 0`) or your cumulative `returns` are low, play aggressively: actively close distance, hunt an aligned nose-level angle, and strike as soon as a glove lines up—do not circle passively and do not spam a whiffing action.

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
1. Identify your boxer (white or black), the opponent, their **nose/head** level, and your proximity to the orange ring border in the latest frame.
2. Check the top HUD for current score and remaining time, and check `last_reward` / `returns`—if reward is low or stagnant (`<= 0`), prioritize aggressive engagement.
3. Check relative positions: ensure you are horizontally beside the opponent (not stacked vertically) and check whether **either** your upper glove or your lower glove is at the same horizontal `Y` level as the opponent's **nose/head**.
4. Act aggressively and decisively:
   - If pinned against an orange border or just hit (`last_reward < 0`), do not push into the border or pace up and down along the edge—immediately escape diagonally (`6`–`9`) away from the border toward the ring center without pressing Fire.
   - If beside the opponent in reach with **either** glove level with their **nose/head**, **attack immediately** (`1` or `10`–`17` toward them)—unless your recent punches have been missing, in which case shift vertically (`2`/`5`) or diagonally (`6`–`9`) to find a hitting lane.
   - If out of reach, stacked vertically, or switching sides, move without fire (`2`–`9`, using diagonals `6`–`9` to close both axes faster).
5. Verify hit results visually on the next frame (never assume a hit from animation alone).

## 7. Required Output Format
Return **only** a single valid JSON object on one line:

{"me":"<pos>","opp":"<pos>","action":N}

- Replace `<pos>` with a short 1–2 word ring location for your boxer (`me`) and the opponent (`opp`), e.g. `top-left`, `top-right`, `center`, `bottom-left`, `bottom-right`, `left`, `right`, `top`, `bottom`.
- Replace `N` with an integer from `0` to `17`.
- Start with `{` and end with `}`.
- **No** Markdown code fences, **no** explanations, **no** extra keys, and **no** text before or after the JSON.

