# AI Tennis visual specification

Reference read: `output/imagegen/menu-options/option-b-bold-court-menu.png`, 1280×720.

## Measured menu layout

- Full-width dark teal top bar: 126 px high.
- Title at 48 px bold; subtitle at 18 px bold.
- Original three-card layout remains the approved B reference; the tutorial variant mockup uses four equal 280×184 px cards, approximately 20 px corners, in one row.
- Lower settings/action band begins around y=581 px; settings card is approximately 469×71 px, primary action approximately 383×71 px.
- Main action and selected mode use lemon `#F6D84A`; inactive cards use deep teal `#0A3439`.

## Typography

- Segoe UI Bold for title, card labels, score, and primary actions.
- Segoe UI Regular for instructions, live status, camera copy, and descriptions.
- UI text is rendered by Panda3D so it remains sharp and accessible over generated artwork.

## Components

- Mode card: rounded flat panel, short title, one-line action hint, selected state in lemon.
- Primary button: lemon fill, ink label, arrow mark rendered as text or line geometry.
- Secondary button: deep/medium teal fill, cream label.
- Status chip: compact pill with coral state dot and concise status.
- Camera preview: framed image with code-rendered camera name and signal state; the match HUD uses a compact version in its lower-right corner.
- Match HUD: compact score plate, server marker, small color-coded feedback card in the lower-left margin, and camera status.
- Modal/pause/result panels: flat opaque or lightly translucent surfaces, consistent corner system and border treatment.

## Tutorial mode variant

- References: `.design/screens/home-tutorial-mode.png` and `.design/screens/tutorial.png`, composed from the approved B menu and match HUD references.
- Keep the selected court artwork, ink header, yellow active card, deep-teal inactive cards, and existing settings/action row.
- The match HUD keeps its score/status/camera hierarchy. During lessons, the score plate becomes a six-step title, the lower-left feedback card shows the current instruction, and the live camera preview keeps its colored pose skeleton.
- No new bitmap artwork is needed: the skeleton, phase tag, progress, and court players are code-native.

## Rendering constraints

- Fixed 16:9 design canvas at 1280×720; the desktop process opts into DPI awareness so the requested physical window keeps that canvas intact.
- Flat UI colors only; no gradients, glows, glass effects, or generated text.
- Keep essential controls and copy inside the safe area at 1280×720; position every code-rendered element from that same reference canvas.
