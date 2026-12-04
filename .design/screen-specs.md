# AI Tennis screen specifications

## Main menu

- Purpose: choose a mode and begin a match.
- Layout: full-bleed selected court artwork, 126 px ink header, four center mode cards, settings/action row at the bottom.
- Components: AI match, training, tutorial, local 2-player; difficulty control; camera setup entry and status; primary start button.
- Interactions: mode selection, cycle AI difficulty, open camera setup, start.
- States: selected mode, AI difficulty, camera ready/off/error, camera startup, local multiplayer selection.

## Camera setup and calibration

- Purpose: select camera devices, inspect tracking preview, and calibrate each player.
- Layout: dark teal top title band, two large preview tiles, paired player setting cards, action/status footer; calibration progress panel above the previews. In single-player modes, the second tile stays visible with a short local-multiplayer explanation.
- Components: camera index selectors, shared-camera toggle, refresh, start/stop tracking, dominant-hand controls, separate player calibration buttons, preview placeholders and status.
- Interactions: refresh camera list, change camera, switch shared/local feeds, start/stop tracking, begin/cancel/finish calibration, return to menu or pause.
- States: no camera, scanning, tracking, tracker error with keyboard fallback, ready stance, forehand, backhand, serve, calibration complete.

## Match HUD

- Purpose: keep score, server, hit feedback, and input state legible without covering play.
- Layout: floating top elements without a full-width bar (logo chip, two-line score plate with server marker, camera status chip with tracking dot, pause button); feedback card in the lower-left margin; 4:3 live camera preview with swing-phase line in the lower-right corner (in local 2-player mode with two cameras, player 2's preview stacks above player 1's). Nothing is placed at the bottom centre, where the near player stands; the swing-phase line under the preview replaces the old bottom control reminder.
- Components: point/game/set score, server and service court, training swing quality, color-coded contact feedback, corner camera preview, camera/tracker state, Esc pause hint.
- Interactions: motion-controlled movement and arm-swing hit; keyboard fallback; Esc pause; R replay; H dominant-hand toggle; 1/2 demo point.
- States: serve, rally, point result, waiting for next ball, tracking lost, training quality, finished match.

## Pause

- Purpose: safely stop the match and expose match actions.
- Layout: centered deep-teal panel over the court with the current score and four vertically stacked controls.
- Components: resume, camera setup, restart match, main menu.
- Interactions: resume preserves rally state; restart resets match; menu exits to home; Esc resumes.

## Match result

- Purpose: celebrate a completed match and offer a next action.
- Layout: centered result panel over the court; winner heading, final set score, replay and main-menu actions.
- Components: winner copy, set summary, replay, main menu.
- States: winner is derived from the match score; no result screen in training mode.

## Tutorial mode

- Purpose: teach camera framing, torso movement, swing preparation, forehand, backhand, and serve before free practice.
- Layout: reuse the match HUD without a new full-screen panel; replace the score plate with tutorial title and step count, use a lower-left lesson card (instruction, progress bar, live camera reading, feedback), keep the annotated camera preview visible at lower right. Balls are not fed during lessons.
- Components: six-step progress, movement-specific instruction, camera tracking state, colored pose skeleton and phase tag, completion message.
- Interactions: stand in frame for step 1; move body both left and right for step 2; hold the prepared-arm pose for step 3; register forehand, backhand, and serve gestures for steps 4–6. Esc opens pause and camera settings; R restarts the lesson.
- States: camera unavailable, framing detected, movement direction detected, arm prepared, gesture recognized, tutorial complete and free training.
