# AI Tennis generated asset plan

All generation stays local on the authorized ComfyUI server at `127.0.0.1:8188`. Final game textures contain no typography or logos; all UI text is rendered in code.

| Asset | Project path | Reference/use | Output |
| --- | --- | --- | --- |
| Selected B court background | `game/assets/ui/menu-court-background.png` | Approved B mockup art; main menu only | Opaque 16:9 PNG |
| Teal hard-court material | `game/assets/textures/court-surface.png` | Generated for 3D play surface; tileable top-down material without lines | Opaque tileable PNG |
| Dark court apron material | `game/assets/textures/court-apron.png` | Generated for surrounding floor; tileable top-down material | Opaque tileable PNG |
| Tennis ball felt | `game/assets/textures/tennis-ball-felt.png` | Generated close-up felt material for the 3D ball; no seams or text | Opaque tileable PNG |
| Player 1 jersey knit | `game/assets/textures/player-teal-jersey.png` | Locally generated fabric detail, palette-mapped to the teal player | Opaque tileable PNG |
| Player 2 jersey knit | `game/assets/textures/player-coral-jersey.png` | Same generated fabric detail, palette-mapped to the coral player | Opaque tileable PNG |

The court maps use grain from local `court-surface-raw.png`; the jersey maps use a clean fabric crop from local `player-jersey-fabric-raw.png`. `tmp/imagegen/process_game_textures.py` applies the palettes and edge matching. Prompts and seeds are recorded in `tmp/imagegen/generate_game_textures.py`; the jersey preview is `output/imagegen/game-textures/character-texture-preview.png`. Earlier raw apron and ball variants were rejected and are not production assets. The selected background source is `output/imagegen/menu-options/option-b-bold-court.png`.
