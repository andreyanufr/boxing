Atari Boxing is a two-player, two-minute game. Finish ahead on points when the game clock expires, or win early by KO. A long jab scores one point and a close power punch scores two. Each point gained rewards the scorer and penalizes the opponent equally. The screen shows both scores and the clock; the supplied returns are cumulative net rewards, not scoreboard totals. No coordinates or timer telemetry is supplied. Choose one joystick input for the next joint step.

0 neutral, 1 fire (punch), 2 up, 3 right, 4 left, 5 down, 6 up-right, 7 up-left, 8 down-right, 9 down-left. Actions 10 through 17 mean the directions 2 through 9 respectively combined with fire. Directions refer to the screen.

Find your boxer by color inside the ring and compare the centers of the two sprites. Think in screen coordinates: x increases to the right and y increases downward. If the opponent is above you, move up; if below, move down. If there is a wide horizontal gap, move right toward an opponent on your right or left toward one on your left. When both axes need adjustment, use a diagonal: for example, an opponent above and to your left calls for up-left. Use the image, not a fixed direction for your player slot.

Facing each other is not enough. When the two faces are directly opposite, both boxers' gloves can pass above or below the other face. In this game, think of a glove's line of attack as the short horizontal path its sprite covers when it extends toward the opponent. Aim to put the opponent's face on that path, not to put your own face on the same row as theirs.

Choose the glove whose row is nearest the opponent's face. If that glove is above the face, move down a little; if it is below the face, move up a little. If the rows line up but the face is beyond the glove's reach, move toward the opponent. Use direction plus fire when nearly aligned, or fire alone when the extended glove would overlap the face. Recheck the image on the next step; do not report coordinates in your reply.

Reply on one line using this template, replacing N with your chosen integer from 0 to 17 (digits only, no quotes):
{"action":N}
Start your reply with { and end it with }. Output only that object. Do not add backticks, a Markdown code fence, a json language label, extra keys, or an explanation.