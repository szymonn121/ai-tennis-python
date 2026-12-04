# AI Tennis design language

## Approved direction

- First-screen reference: `.design/options/option-b-bold-court-menu.png` (approved source: `output/imagegen/menu-options/option-b-bold-court-menu.png`).
- Product: a Windows desktop tennis game controlled primarily by whole-body positioning and real arm swings, with keyboard fallback.
- Platform and canvas: Panda3D desktop window, designed for 1280×720 and scaled with the window aspect ratio.
- All UI copy, labels, score, status, and buttons are native Panda3D text and controls. Generated images contain no words or logos.

## Visual tokens

| Token | Hex | Use |
| --- | --- | --- |
| Ink | `#073C40` | Header, primary text on light cards, dark screen base |
| Teal | `#0E5554` | Secondary controls and camera panels |
| Deep teal | `#0A3439` | Unselected mode cards, dark HUD cards |
| Court teal | `#21878A` | Court surface and active world accents |
| Lemon | `#F6D84A` | Selected mode and primary action |
| Cream | `#FFF4D8` | High-contrast text and light surfaces |
| Muted mint | `#B6D7CD` | Supporting labels and quiet status text |
| Coral | `#EF8158` | Small motion, point, and camera accents |

Use solid UI fills, no gradients, restrained borders, and generous 8 px spacing. Mode cards use an approximately 20 px corner radius; compact chips use a pill radius. The type family is Windows Segoe UI, with bold display and button labels and regular supporting copy. Minimal line marks and geometric ball icons stay code-native.

## Screen system

1. Main menu: game title, four mode cards, AI difficulty, camera setup entry, live camera state, and a single start action.
2. Camera setup: one or two live previews, camera selection, shared-camera toggle, refresh/start/stop actions, player hand setting, and calibration entry.
3. Calibration: camera preview remains visible while the player completes ready stance, forehand, backhand, and serve steps; show current step, progress, and cancel/complete actions.
4. Match HUD: tennis score and server, clear swing feedback, camera tracking state, and compact movement/help prompts.
5. Pause: resume, camera setup, restart, and return to main menu.
6. Match result: winner and final set score, replay, and return to menu.
7. Tutorial mode: six movement lessons with live skeleton feedback, a current-step cue, completion state, and a path into free training.

## Artwork rules

- Use the selected B court illustration as the menu background reference.
- Generate the in-world court and ball material textures with the already-authorized local ComfyUI workflow.
- Keep generated textures free of UI, words, numbers, logos, and court markings; court geometry and labels remain code-native.
- Court boundaries, net, simple player geometry, icons, cards, and all typography remain Panda3D geometry or controls.

## Product behavior

- Preserve AI match, training, and local two-player modes; difficulty, camera indexes, shared-camera behavior, and camera controls persist through the existing settings layer.
- Keep actual arm-swing detection as the hit action. Keyboard controls remain available for fallback and demonstration.
- Keep calibration per player and preserve the existing forehand, backhand, serve sequence and measured speed/reach values.
- Pause stops match simulation. Replay resets the score and rally. Returning to the main menu starts a fresh match on the next launch.
- Camera and tracker errors remain visible in concise status copy with keyboard fallback available.
