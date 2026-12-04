"""Pętla meczu, ruch pomocniczy zawodnika, zamachy, kontakt rakiety i fizyka piłki.

Układ współrzędnych: x w poprzek kortu, y wzdłuż kortu (gracz 1 po stronie
y < 0, gracz 2 po stronie y > 0), z w górę. Jednostki to metry.
"""

from __future__ import annotations

import math
import random

from rules.tennis import TennisScore


DIFFICULTY = {
    "łatwy": {"reaction": 0.46, "speed": 4.0, "error": 0.24, "reach": 1.35},
    "normalny": {"reaction": 0.31, "speed": 5.0, "error": 0.15, "reach": 1.55},
    "trudny": {"reaction": 0.20, "speed": 6.0, "error": 0.09, "reach": 1.75},
    "ekspert": {"reaction": 0.12, "speed": 7.0, "error": 0.055, "reach": 1.95},
}

# Siła wspomagania ruchu człowieka (0 = tylko ciało gracza, 1 = pełny autopilot).
# W meczu dwóch osób postać pomaga mniej, więc trzeba się ustawić samemu.
ASSIST = {
    "ai": {"lateral": 0.55, "depth": 0.85, "reach": 1.45},
    "training": {"lateral": 0.60, "depth": 0.85, "reach": 1.55},
    "local": {"lateral": 0.22, "depth": 0.60, "reach": 1.10},
}


class TennisMatch:
    """Sterowanie meczu; odbicie gracza zachodzi wyłącznie po zdarzeniu zamachu."""

    GRAVITY = 9.81
    BALL_RADIUS = 0.19          # piłka jest powiększona dla czytelności
    COURT_X = 4.115             # linia boczna kortu singlowego
    BASELINE_Y = 11.885
    SERVICE_Y = 6.40
    NET_HEIGHT = 0.914
    LINE_TOLERANCE = 0.06
    PLAYER_X_LIMIT = 5.6
    HOME_DEPTH = 12.2
    SWING_WINDOW = 0.32         # s, w których zamach może jeszcze trafić piłkę
    CONTACT_DEPTH = 1.15        # m przed/za punktem kontaktu
    SERVE_ANY_STROKE_AFTER = 5.0

    SERVE_POWER = {
        "control": {"pace": 0.85, "spread": 0.10, "fault": 0.6},
        "balanced": {"pace": 1.0, "spread": 0.25, "fault": 1.0},
        "power": {"pace": 1.16, "spread": 0.50, "fault": 1.5},
    }

    def __init__(self, mode: str = "ai", difficulty: str = "normalny", serve_power: str = "balanced",
                 hands: list[str] | None = None):
        self.mode = mode
        self.difficulty = difficulty if difficulty in DIFFICULTY else "normalny"
        self.serve_power = serve_power if serve_power in self.SERVE_POWER else "balanced"
        self.hands = list(hands) if hands else ["prawa", "prawa"]
        self.rng = random.Random()
        self.reset()

    # ----------------------------------------------------------------- stan
    def reset(self) -> None:
        self.score = TennisScore()
        self.positions = [0.0, 0.0]
        self.depths = [-self.HOME_DEPTH, self.HOME_DEPTH]
        self.velocities = [[0.0, 0.0], [0.0, 0.0]]
        self.ball = [0.4, -self.HOME_DEPTH + 0.3, 2.3]
        self.velocity = [0.0, 0.0, 0.0]
        training = self.mode == "training"
        self.phase = "training_wait" if training else "serve"
        self.message = (
            "Trening: za chwilę poleci piłka. Odbij ją zamachem."
            if training else "Serwujesz: unieś rękę nad głowę, przytrzymaj i opuść ją szybko."
        )
        self.message_until = 5.0
        self.phase_timer = 1.2 if training else 0.75
        self.serve_wait = 0.0
        self.serve_faults = 0
        self.serve_in_flight = False
        self.last_striker: int | None = None
        self.hitter = 0
        self.bounce_count = 0
        self.last_bounce_side = 0
        self.ai_due: float | None = None
        self.ai_plan: dict | None = None
        self.racket_angles = [0.0, 0.0]
        self.racket_swing_time = [-10.0, -10.0]
        self.swing_anim: list[tuple[str, float]] = [("", -10.0), ("", -10.0)]
        self.pending_swings: dict[int, dict] = {}
        self.time = 0.0
        self.rally_count = 0
        self.rally_hits = 0
        self.target_marker: tuple[float, float, int] | None = None
        self.contact_predictions: list[tuple[float, float, float, float] | None] = [None, None]
        self.last_contact_quality: float | None = None
        self.last_point_winner: int | None = None
        self.event_serial = 0
        self.visual_event: tuple[int, str, tuple[float, float, float]] | None = None
        self.feeding_paused = False
        self._place_ball_for_serve()

    def _signal(self, kind: str, position: list[float] | None = None) -> None:
        point = position if position is not None else self.ball
        self.event_serial += 1
        self.visual_event = (self.event_serial, kind, (float(point[0]), float(point[1]), float(point[2])))

    def _say(self, text: str, seconds: float = 2.0) -> None:
        self.message = text
        self.message_until = self.time + seconds

    @property
    def server(self) -> int:
        return self.score.server_for_point

    @property
    def in_play(self) -> bool:
        return self.phase == "rally"

    def set_mode(self, mode: str, difficulty: str | None = None) -> None:
        self.mode = mode
        if difficulty:
            self.difficulty = difficulty if difficulty in DIFFICULTY else "normalny"
        self.reset()

    @staticmethod
    def side_of(player: int) -> int:
        """Znak połowy kortu gracza: -1 dla gracza 1, +1 dla gracza 2."""
        return -1 if player == 0 else 1

    def forehand_axis(self, player: int) -> float:
        """Kierunek osi x po stronie forehandu postaci (w świecie)."""
        right_handed = (self.hands[player] if player < len(self.hands) else "prawa") == "prawa"
        facing_positive = player == 0
        return (1.0 if right_handed else -1.0) * (1.0 if facing_positive else -1.0)

    def is_human(self, player: int) -> bool:
        if player == 0:
            return True
        return self.mode == "local"

    # ----------------------------------------------------------------- pętla
    def update(self, dt: float, player_inputs: list[float], swings: dict[int, dict], now: float,
               depth_inputs: list[float] | None = None) -> None:
        dt = min(max(dt, 0.0), 0.05)
        self.time += dt
        self._move_players(player_inputs, depth_inputs or [0.0, 0.0], dt)
        for player, event in swings.items():
            if player in (0, 1):
                self._handle_swing(player, event)

        if self.phase == "training_wait":
            if not self.feeding_paused:
                self.phase_timer -= dt
                if self.phase_timer <= 0:
                    self._feed_training_ball()
        elif self.phase == "point_pause":
            self.phase_timer -= dt
            if self.phase_timer <= 0 and self.score.match_winner is None:
                self.phase = "serve"
                self.phase_timer = 0.9
                self.serve_wait = 0.0
                self._place_ball_for_serve()
                who = "Ty" if self.server == 0 and self.mode == "ai" else f"gracz {self.server + 1}"
                court = "prawe" if self.score.service_court == "deuce" else "lewe"
                self._say(f"Serwuje {who} • pole {court}", 2.4)
        elif self.phase == "serve":
            self.phase_timer -= dt
            self.serve_wait += dt
            self._place_ball_for_serve()
            if self.mode == "ai" and self.server == 1 and self.phase_timer <= 0:
                self._ai_serve()
        elif self.phase == "rally":
            self._physics(dt)
            if self.phase == "rally":
                self._check_pending_contacts()
            if self.phase == "rally" and self.mode == "ai" and self.hitter == 1:
                self._ai_think()
            if self.phase == "rally" and self.time - self.rally_count > 9.0:
                if self.mode == "training":
                    self._training_reset("Piłka minęła kort. Przygotuj się do następnej.")

        self._expire_swings()
        if self.score.match_winner is not None:
            self.message = f"Koniec meczu • wygrywa gracz {self.score.match_winner + 1}! Naciśnij R, aby zagrać ponownie."
        if self.time > self.message_until and self.phase == "rally":
            self.message = ""
        for i in range(2):
            elapsed = self.time - self.racket_swing_time[i]
            self.racket_angles[i] = math.sin(min(1.0, elapsed / 0.42) * math.pi) * 68 if elapsed < 0.42 else 0.0
        self._update_target()

    # ------------------------------------------------------------ prognoza
    def predict_contact(self, player: int, max_time: float = 2.6) -> tuple[float, float, float, float] | None:
        """Gdzie piłka będzie najlepsza do odbicia przez gracza: (x, y, z, czas)."""
        if self.phase != "rally" or self.hitter != player:
            return None
        side = self.side_of(player)
        x, y, z = self.ball
        vx, vy, vz = self.velocity
        if vy * side <= 0.05:
            return None
        bounced = self.bounce_count > 0 and self.last_bounce_side == side
        step = 1.0 / 60.0
        t = 0.0
        best = None
        rising = None
        limit = self.BASELINE_Y + 2.6
        while t < max_time:
            vz -= self.GRAVITY * step
            x += vx * step
            y += vy * step
            z += vz * step
            t += step
            if z <= self.BALL_RADIUS and vz < 0:
                z = self.BALL_RADIUS
                vz = -vz * 0.70
                vx *= 0.86
                vy *= 0.86
                if y * side > 0:
                    if bounced:
                        break
                    bounced = True
            if y * side <= 0.8:
                continue
            # Najlepsza strefa: po koźle, piłka opada w zakresie 0,55–1,6 m.
            # Gdy taki punkt jest daleko za linią, lepiej wziąć piłkę wznoszącą.
            if bounced and 0.55 <= z <= 1.6:
                if vz > 0.5:
                    if rising is None:
                        rising = (x, y, z, t)
                elif y * side <= limit or rising is None:
                    return x, y, z, t
                else:
                    return rising
            if y * side > self.BASELINE_Y + 4.0:
                best = rising or (x, y, z, t)
                break
        return best or rising

    # ----------------------------------------------------------------- ruch
    def _move_players(self, inputs: list[float], depth_inputs: list[float], dt: float) -> None:
        config = DIFFICULTY[self.difficulty]
        assist = ASSIST.get(self.mode, ASSIST["ai"])
        for player in range(2):
            side = self.side_of(player)
            manual = max(-5.0, min(5.0, inputs[player] if player < len(inputs) else 0.0))
            prediction = self.predict_contact(player)
            self.contact_predictions[player] = prediction
            ai_controlled = (self.mode == "ai" and player == 1) or (self.mode == "training" and player == 1)
            home_depth = side * self.HOME_DEPTH
            depth_manual = max(-1.0, min(1.0, depth_inputs[player] if player < len(depth_inputs) else 0.0))
            manual_depth = home_depth - side * depth_manual * 2.2

            if prediction is not None:
                px, py = prediction[0], prediction[1]
                # Ustaw piłkę po stronie forehandu, mniej więcej na długość ramienia.
                stand_x = px - self.forehand_axis(player) * 0.7
                stand_y = py + side * 0.35
                if ai_controlled:
                    target_x, target_y = stand_x, stand_y
                else:
                    target_x = manual * (1.0 - assist["lateral"]) + stand_x * assist["lateral"]
                    target_y = manual_depth * (1.0 - assist["depth"]) + stand_y * assist["depth"]
            elif ai_controlled:
                target_x = self.ball[0] * 0.3 if self.phase == "rally" else self.positions[player]
                target_y = home_depth
                if self.phase == "serve" and self.server == player:
                    target_x = self._serve_stand_x(player)
            else:
                target_x = manual
                target_y = manual_depth
                if self.phase == "serve" and self.server == player:
                    # Serwujący stoi za linią końcową, po właściwej stronie.
                    target_x = self._serve_stand_x(player) + manual * 0.15
                    target_y = side * (self.BASELINE_Y + 0.5)

            if self.phase == "serve" and self.server != player:
                target_y = side * (self.BASELINE_Y + 0.3)
                receive_x = -self._serve_stand_x(1 - player) * 0.9
                target_x = receive_x if ai_controlled else manual * 0.5 + receive_x * 0.5

            target_x = max(-self.PLAYER_X_LIMIT, min(self.PLAYER_X_LIMIT, target_x))
            depth_limit = (-self.BASELINE_Y - 4.0, -2.0) if player == 0 else (2.0, self.BASELINE_Y + 4.0)
            target_y = max(depth_limit[0], min(depth_limit[1], target_y))
            if ai_controlled:
                speed = config["speed"] if self.mode == "ai" else 6.0
            else:
                speed = 6.4
            old_x, old_y = self.positions[player], self.depths[player]
            new_x = old_x + max(-speed * dt, min(speed * dt, target_x - old_x))
            new_y = old_y + max(-speed * 0.8 * dt, min(speed * 0.8 * dt, target_y - old_y))
            self.positions[player] = max(-self.PLAYER_X_LIMIT, min(self.PLAYER_X_LIMIT, new_x))
            self.depths[player] = new_y
            if dt > 0:
                self.velocities[player] = [(self.positions[player] - old_x) / dt, (new_y - old_y) / dt]

    def _serve_stand_x(self, player: int) -> float:
        # Pole "deuce" to prawa strona serwującego (patrząc na siatkę).
        deuce = self.score.service_court == "deuce"
        right_of_server = 1.0 if player == 0 else -1.0
        return right_of_server * (0.9 if deuce else -0.9)

    def _place_ball_for_serve(self) -> None:
        if self.phase != "serve":
            return
        player = self.server
        side = self.side_of(player)
        bounce = abs(math.sin(self.time * 3.2)) * 0.25
        self.ball = [
            self.positions[player] + self.forehand_axis(player) * 0.25,
            self.depths[player] - side * 0.35,
            1.7 + bounce,
        ]
        self.velocity = [0.0, 0.0, 0.0]

    # -------------------------------------------------------------- zamachy
    def _handle_swing(self, player: int, event: dict) -> None:
        shot_type = str(event.get("type", "forehand"))
        speed = max(0.0, min(5.0, float(event.get("speed", 2.7))))
        direction = max(-1.0, min(1.0, float(event.get("direction", 0.0))))
        reach_multiplier = max(0.8, min(1.2, float(event.get("reach", 1.0))))
        confidence = max(0.0, min(1.0, float(event.get("confidence", 1.0))))
        manual = shot_type == "manual"
        self.racket_swing_time[player] = self.time
        anim = shot_type if shot_type in ("forehand", "backhand", "serwis") else self._auto_stroke(player)
        if self.phase == "serve" and player == self.server:
            anim = "serwis"
        self.swing_anim[player] = (anim, self.time)

        if self.score.match_winner is not None:
            return
        if self.mode == "training":
            if self.phase == "training_wait":
                if shot_type in ("serwis", "manual") and player == 0 and not self.feeding_paused:
                    self._training_serve(speed, direction)
                return
        if self.phase == "serve":
            if player != self.server or not self.is_human(player):
                return
            if not manual and shot_type != "serwis":
                if self.serve_wait < self.SERVE_ANY_STROKE_AFTER:
                    self._say("To był " + shot_type + " • do serwisu unieś rękę nad głowę, przytrzymaj i opuść ją.", 2.4)
                    return
            if not manual and speed < 1.2:
                self._say("Serwis za słaby • opuść rękę szybciej, całym przedramieniem.", 2.0)
                return
            self._serve(player, speed, direction, human=True, confidence=confidence, manual=manual)
            return
        if self.phase != "rally" or player != self.hitter:
            return
        side = self.side_of(player)
        incoming = self.velocity[1] * side > 0.0 and self.ball[1] * side > -1.0
        if not incoming:
            self._signal("miss")
            self._say("Za wcześnie • poczekaj, aż piłka przeleci nad siatką.", 1.8)
            return
        self.pending_swings[player] = {
            "type": shot_type,
            "speed": speed,
            "direction": direction,
            "reach": reach_multiplier,
            "confidence": confidence,
            "time": self.time,
            "closest": None,
        }
        self._check_pending_contacts()

    def _auto_stroke(self, player: int) -> str:
        offset = (self.ball[0] - self.positions[player]) * self.forehand_axis(player)
        return "forehand" if offset >= -0.15 else "backhand"

    def _contact_geometry(self, player: int, swing: dict):
        """Zwraca (dx, signed_dy, z, reach) piłki względem punktu kontaktu rakiety."""
        side = self.side_of(player)
        assist = ASSIST.get(self.mode, ASSIST["ai"])
        manual = swing["type"] == "manual"
        reach = (1.6 if manual else assist["reach"]) * swing["reach"]
        contact_y = self.depths[player] - side * 0.35
        # Dodatnie: piłka jeszcze przed punktem kontaktu (zamach za wcześnie).
        signed_dy = (self.ball[1] - contact_y) * -side
        lateral = (self.ball[0] - self.positions[player]) * self.forehand_axis(player)
        return lateral, signed_dy, self.ball[2], reach

    def _check_pending_contacts(self) -> None:
        if self.phase != "rally":
            return
        for player in list(self.pending_swings):
            if player != self.hitter:
                self.pending_swings.pop(player, None)
                continue
            swing = self.pending_swings[player]
            lateral, signed_dy, z, reach = self._contact_geometry(player, swing)
            side_ok = True
            if swing["type"] == "forehand":
                side_ok = lateral >= -0.35
            elif swing["type"] == "backhand":
                side_ok = lateral <= 0.35
            lateral_gap = max(0.0, abs(lateral) - 0.2)
            closeness = abs(signed_dy) + lateral_gap
            if swing["closest"] is None or closeness < swing["closest"][0]:
                swing["closest"] = (closeness, lateral, signed_dy, z, reach)
            in_depth = abs(signed_dy) <= self.CONTACT_DEPTH
            in_reach = lateral_gap <= reach
            in_height = 0.22 <= z <= 2.7
            if in_depth and in_reach and in_height:
                self.pending_swings.pop(player, None)
                self._player_return(player, swing, lateral, signed_dy, z, reach, side_ok)

    def _expire_swings(self) -> None:
        for player in list(self.pending_swings):
            swing = self.pending_swings[player]
            if self.time - swing["time"] <= self.SWING_WINDOW:
                continue
            self.pending_swings.pop(player, None)
            if self.phase != "rally" or player != self.hitter:
                continue
            closest = swing.get("closest")
            self._signal("miss")
            if closest is None:
                self._say("Rakieta nie dosięgła piłki • ustaw się bliżej.", 1.8)
                continue
            _, lateral, signed_dy, z, reach = closest
            if abs(lateral) - 0.2 > reach:
                text = "Za daleko w bok • przesuń tułów w stronę piłki."
            elif signed_dy > self.CONTACT_DEPTH:
                text = "Za wcześnie • zamachnij się, gdy piłka będzie przy postaci."
            elif signed_dy < -self.CONTACT_DEPTH:
                text = "Za późno • piłka minęła rakietę."
            elif z > 2.7:
                text = "Piłka za wysoko • poczekaj, aż opadnie."
            elif z < 0.22:
                text = "Piłka za nisko • zamachnij się wcześniej."
            else:
                text = "Pudło • piłka minęła rakietę."
            self._say(text, 2.0)

    def _player_return(self, player: int, swing: dict, lateral: float, signed_dy: float, z: float,
                       reach: float, side_ok: bool) -> None:
        shot_type = swing["type"]
        speed = swing["speed"]
        manual = shot_type == "manual"
        if self.mode == "local" and not manual and speed < 1.3:
            self._signal("miss")
            self._say("Za lekki zamach • uderz piłkę zdecydowanie, całym przedramieniem.", 1.8)
            return
        timing = max(0.0, 1.0 - abs(signed_dy) / self.CONTACT_DEPTH)
        reach_quality = max(0.0, 1.0 - max(0.0, abs(lateral) - 0.2) / max(0.3, reach))
        height = max(0.0, 1.0 - abs(z - 1.05) / 1.8)
        speed_quality = max(0.2, min(1.0, speed / 3.0)) if not manual else 0.8
        quality = 0.40 * timing + 0.22 * reach_quality + 0.18 * height + 0.20 * speed_quality
        if not manual:
            quality *= 0.75 + 0.25 * swing["confidence"]
        note = ""
        if not side_ok:
            quality *= 0.65
            note = " • lepszy byłby " + ("backhand" if shot_type == "forehand" else "forehand")
        quality = max(0.0, min(1.0, quality))
        self.last_contact_quality = quality
        self.swing_anim[player] = (shot_type if shot_type != "manual" else self._auto_stroke(player), self.time)

        side = self.side_of(player)
        target_side = -side
        # Moment kontaktu steruje kierunkiem: wcześnie = po krosie, późno = wzdłuż linii.
        aim = max(-1.0, min(1.0, signed_dy / self.CONTACT_DEPTH))
        fh_axis = self.forehand_axis(player)
        stroke_axis = fh_axis if shot_type != "backhand" else -fh_axis
        target_x = -stroke_axis * aim * 2.4 + self.positions[player] * 0.25
        spread = (1.0 - quality) * (2.1 if self.mode == "local" else 1.5)
        target_x += self.rng.uniform(-spread, spread)
        depth = 6.8 + min(2.6, speed * 0.5) * (0.55 + quality * 0.45) + self.rng.uniform(-spread, spread) * 0.9
        target_x = max(-5.2, min(5.2, target_x))
        target_y = target_side * max(2.5, min(13.5, depth))
        net_error = quality < 0.32 and self.rng.random() < (0.32 - quality) * 2.2
        start_z = max(0.45, self.ball[2])
        self.ball[2] = start_z
        if net_error:
            travel = 0.55
            target_y = target_side * 1.0
        else:
            pace = 1.7 - min(5.0, speed) * 0.10 - quality * 0.22
            travel = max(0.95, min(1.75, pace))
        launch_z = (self.BALL_RADIUS - start_z + 0.5 * self.GRAVITY * travel * travel) / travel
        self.velocity = [(target_x - self.ball[0]) / travel, (target_y - self.ball[1]) / travel, launch_z]
        if not net_error:
            self._ensure_net_clearance()
        self._signal("hit", self.ball)
        self.phase = "rally"
        self.serve_in_flight = False
        self.last_striker = player
        self.hitter = 1 - player
        self.bounce_count = 0
        self.last_bounce_side = 0
        self.ai_due = None
        self.ai_plan = None
        self.rally_count = self.time
        self.rally_hits += 1
        self._say(self._shot_feedback(shot_type, quality, speed) + note, 2.3)
        self.racket_swing_time[player] = self.time

    def _ensure_net_clearance(self) -> None:
        vy = self.velocity[1]
        if abs(vy) < 1e-3:
            return
        t_net = -self.ball[1] / vy
        if t_net <= 0:
            return
        z_net = self.ball[2] + self.velocity[2] * t_net - 0.5 * self.GRAVITY * t_net * t_net
        needed = self.NET_HEIGHT + self.BALL_RADIUS + 0.25
        if z_net < needed:
            self.velocity[2] += (needed - z_net) / t_net

    @staticmethod
    def _shot_feedback(shot_type: str, quality: float, speed: float) -> str:
        side = {"forehand": "Forehand", "backhand": "Backhand", "serwis": "Serwis", "manual": "Odbicie"}.get(shot_type, "Odbicie")
        quality_word = "czysto!" if quality >= 0.70 else "w grze" if quality >= 0.42 else "słabo"
        power_word = "mocne" if speed >= 3.1 else "lekkie"
        return f"{side} • {quality_word} • {power_word} uderzenie"

    # ---------------------------------------------------------------- serwis
    def _serve(self, player: int, speed: float, direction: float, human: bool = False,
               confidence: float = 1.0, manual: bool = False) -> None:
        server_side = self.side_of(player)
        receiver_side = -server_side
        tuning = self.SERVE_POWER[self.serve_power] if human else self.SERVE_POWER["balanced"]
        adjusted_speed = speed * tuning["pace"]
        quality = max(0.25, min(1.0, adjusted_speed / 4.0)) * (0.8 + 0.2 * confidence)
        # Pole serwisowe po przekątnej: x po przeciwnej stronie niż serwujący.
        box_x = -self._serve_stand_x(player) / 0.9
        target_x = box_x * 2.1 + direction * 0.7 * (1 if player == 0 else -1)
        target_x += self.rng.uniform(-tuning["spread"], tuning["spread"])
        target_y = receiver_side * (self.SERVICE_Y - 1.0 - quality * 0.6)
        fault_chance = 0.0
        if human and not manual:
            base = 0.30 if self.mode == "local" else 0.16
            fault_chance = max(0.0, min(0.45, (1.0 - quality) * base * tuning["fault"] * 2.0))
        elif not human:
            fault_chance = DIFFICULTY[self.difficulty]["error"] * 0.5
        fault_kind = ""
        if self.rng.random() < fault_chance:
            fault_kind = self.rng.choice(("long", "wide", "net"))
            if fault_kind == "long":
                target_y = receiver_side * (self.SERVICE_Y + 0.8 + self.rng.uniform(0.0, 1.0))
            elif fault_kind == "wide":
                target_x = box_x * (self.COURT_X + 0.5 + self.rng.uniform(0.0, 0.6))
        start_x = self.positions[player] + self.forehand_axis(player) * 0.25
        start = [start_x, self.depths[player] - server_side * 0.35, 2.75]
        flight = 1.55 - quality * 0.45
        if fault_kind == "net":
            flight = 0.5
            target_y = receiver_side * 0.8
        self.ball = start
        self._signal("hit", self.ball)
        launch_z = (self.BALL_RADIUS - self.ball[2] + 0.5 * self.GRAVITY * flight * flight) / flight
        self.velocity = [(target_x - start_x) / flight, (target_y - self.ball[1]) / flight, launch_z]
        if fault_kind != "net":
            self._ensure_net_clearance()
        self.phase = "rally"
        self.serve_in_flight = True
        self.last_striker = player
        self.hitter = 1 - player
        self.bounce_count = 0
        self.last_bounce_side = 0
        self.ai_due = None
        self.ai_plan = None
        self.rally_count = self.time
        self.rally_hits = 0
        self.swing_anim[player] = ("serwis", self.time)
        self.racket_swing_time[player] = self.time
        self._say("Serwis! Piłka leci na pole po przekątnej.", 1.6)

    def _ai_serve(self) -> None:
        self._serve(1, self.rng.uniform(2.6, 3.6), self.rng.uniform(-0.5, 0.5))

    def _training_serve(self, speed: float, direction: float) -> None:
        start_x = self.positions[0]
        self.ball = [start_x, self.depths[0] + 0.4, 2.4]
        self._signal("hit", self.ball)
        quality = max(0.18, min(1.0, speed / 4.0))
        travel = 1.55 - quality * 0.25
        target_x = max(-3.6, min(3.6, start_x + direction * 2.2))
        target_y = 8.5
        self.velocity = [(target_x - start_x) / travel, (target_y - self.ball[1]) / travel,
                         (self.BALL_RADIUS - self.ball[2] + 0.5 * self.GRAVITY * travel * travel) / travel]
        self._ensure_net_clearance()
        self.phase = "rally"
        self.serve_in_flight = False
        self.last_striker = 0
        self.hitter = 1
        self.bounce_count = 0
        self.last_bounce_side = 0
        self.rally_count = self.time
        self.last_contact_quality = quality
        self.swing_anim[0] = ("serwis", self.time)
        self._say(self._shot_feedback("serwis", quality, speed) + " • serwis treningowy.", 3.0)

    def _feed_training_ball(self) -> None:
        target_x = self.rng.uniform(-3.0, 3.0)
        target_y = self.rng.uniform(-9.5, -7.0)
        self.ball = [self.rng.uniform(-1.5, 1.5), self.HOME_DEPTH - 1.0, 1.2]
        travel = 1.35
        self.velocity = [
            (target_x - self.ball[0]) / travel,
            (target_y - self.ball[1]) / travel,
            (self.BALL_RADIUS - self.ball[2] + 0.5 * self.GRAVITY * travel * travel) / travel,
        ]
        self._ensure_net_clearance()
        self.phase = "rally"
        self.serve_in_flight = False
        self.last_striker = 1
        self.hitter = 0
        self.bounce_count = 0
        self.last_bounce_side = 0
        self.ai_due = None
        self.rally_count = self.time
        self.swing_anim[1] = ("forehand", self.time)
        self._signal("hit", self.ball)
        self._say("Piłka treningowa • przygotuj zamach i przytrzymaj.", 2.8)

    # ---------------------------------------------------------------- fizyka
    def _physics(self, dt: float) -> None:
        previous = self.ball.copy()
        self.velocity[2] -= self.GRAVITY * dt
        for axis in range(3):
            self.ball[axis] += self.velocity[axis] * dt

        crossed_net = previous[1] * self.ball[1] < 0
        if crossed_net:
            t = previous[1] / (previous[1] - self.ball[1])
            z_at_net = previous[2] + (self.ball[2] - previous[2]) * t
            x_at_net = previous[0] + (self.ball[0] - previous[0]) * t
            if z_at_net < self.NET_HEIGHT + self.BALL_RADIUS and abs(x_at_net) < 6.4:
                self._signal("miss", [x_at_net, 0.0, z_at_net])
                if self.serve_in_flight:
                    if z_at_net > self.NET_HEIGHT and self._predicted_serve_valid():
                        self._serve_let()
                    else:
                        self._serve_fault("Serwis w siatkę.")
                elif self.mode == "training":
                    self._training_reset("Siatka • unieś zamach trochę wyżej.")
                else:
                    winner = 1 - (self.last_striker if self.last_striker is not None else 0)
                    self.message = "Siatka"
                    self._award(winner)
                return

        if previous[2] > self.BALL_RADIUS and self.ball[2] <= self.BALL_RADIUS and self.velocity[2] < 0:
            side = 1 if self.ball[1] > 0 else -1
            second_bounce = (
                not self.serve_in_flight and self.bounce_count >= 1 and self.last_bounce_side == side
            )
            if not second_bounce and not self._inside_court(self.ball[0], self.ball[1]):
                self._ball_out()
                return
            self.ball[2] = self.BALL_RADIUS
            self.velocity[2] *= -0.70
            self.velocity[0] *= 0.86
            self.velocity[1] *= 0.86
            if abs(self.velocity[2]) < 1.2:
                self.velocity[2] = 0.0
            self._signal("bounce", [self.ball[0], self.ball[1], 0.02])
            if self.serve_in_flight:
                if self._valid_service_bounce(side):
                    self.serve_in_flight = False
                    self.serve_faults = 0
                    self.bounce_count = 1
                    self.last_bounce_side = side
                    self.hitter = 1 - (self.last_striker if self.last_striker is not None else 0)
                    self._say("Dobry serwis • odbij piłkę!", 1.6)
                else:
                    self._serve_fault("Błąd serwisowy • piłka poza polem serwisowym.")
                return
            if second_bounce:
                if self.mode == "training":
                    if self.last_striker == 0:
                        self._training_reset("Piłka w korcie • dobre odbicie! Kolejna piłka.")
                    else:
                        self._signal("miss")
                        self._training_reset("Drugi kozioł • ustaw się szybciej do następnej piłki.")
                else:
                    winner = self.last_striker if self.last_striker is not None else 1 - self.hitter
                    self.message = "Drugi kozioł"
                    self._award(winner)
                return
            if self.last_striker is not None and side == self.side_of(self.last_striker):
                self.message = "Piłka spadła po stronie uderzającego"
                self._award(1 - self.last_striker)
                return
            self.bounce_count = 1
            self.last_bounce_side = side
            if self.mode == "training" and self.last_striker == 0 and side == 1:
                self._signal("point", [self.ball[0], self.ball[1], 0.05])
                self._training_reset("Piłka w korcie • dobre odbicie! Kolejna piłka.")
                return

        # Piłka uciekła za kort bez kozła na korcie, np. po odbiciu za linię.
        if abs(self.ball[1]) > self.BASELINE_Y + 9.0 or abs(self.ball[0]) > 12.0:
            if self.bounce_count == 0:
                self._ball_out()
            else:
                winner = self.last_striker if self.last_striker is not None else 0
                if self.mode == "training":
                    self._training_reset("Piłka minęła zawodnika.")
                else:
                    self.message = "Piłka minęła zawodnika"
                    self._award(winner)

    def _inside_court(self, x: float, y: float) -> bool:
        return abs(x) <= self.COURT_X + self.LINE_TOLERANCE and abs(y) <= self.BASELINE_Y + self.LINE_TOLERANCE

    def _valid_service_bounce(self, side: int) -> bool:
        return self._in_service_box(self.ball[0], self.ball[1], side)

    def _in_service_box(self, x: float, y: float, side: int) -> bool:
        server = self.last_striker if self.last_striker is not None else self.server
        receiver_side = -self.side_of(server)
        box_x = -self._serve_stand_x(server) / 0.9
        tol = self.LINE_TOLERANCE
        return (
            side == receiver_side
            and 0.0 < abs(y) <= self.SERVICE_Y + tol
            and abs(x) <= self.COURT_X + tol
            and x * box_x >= -tol
        )

    def _predicted_serve_valid(self) -> bool:
        vz = self.velocity[2]
        height = max(0.0, self.ball[2] - self.BALL_RADIUS)
        flight = (vz + math.sqrt(vz * vz + 2.0 * self.GRAVITY * height)) / self.GRAVITY
        landing_x = self.ball[0] + self.velocity[0] * flight
        landing_y = self.ball[1] + self.velocity[1] * flight
        side = 1 if landing_y > 0 else -1
        return self._in_service_box(landing_x, landing_y, side)

    def _serve_fault(self, reason: str) -> None:
        player = self.last_striker if self.last_striker is not None else self.server
        if self.mode == "training":
            self._signal("miss")
            self._training_reset(reason + " Spróbuj ponownie.")
            return
        self.serve_faults += 1
        if self.serve_faults >= 2:
            self.message = "Podwójny błąd serwisowy"
            self._award(1 - player)
        else:
            self._signal("miss")
            self._say(reason + " Drugi serwis.", 2.2)
            self.phase = "serve"
            self.phase_timer = 1.0
            self.serve_wait = 0.0
            self.serve_in_flight = False
            self._place_ball_for_serve()

    def _serve_let(self) -> None:
        self._signal("let")
        self._say("Let • serwis dotknął siatki, powtórz serwis.", 2.2)
        self.phase = "serve"
        self.phase_timer = 0.9
        self.serve_wait = 0.0
        self.serve_in_flight = False
        self._place_ball_for_serve()

    def _ball_out(self) -> None:
        if self.mode == "training":
            self._signal("miss")
            self._training_reset("Aut • spróbuj trafić bliżej środka kortu.")
            return
        if self.serve_in_flight:
            self._serve_fault("Serwis w aut.")
            return
        winner = 1 - self.last_striker if self.last_striker is not None else 1 - self.hitter
        self._signal("miss", [self.ball[0], self.ball[1], 0.05])
        self.message = "Aut"
        self._award(winner)

    # -------------------------------------------------------------------- AI
    def _ai_think(self) -> None:
        if self.hitter != 1:
            return
        config = DIFFICULTY[self.difficulty]
        if self.ai_plan is None:
            prediction = self.contact_predictions[1] or self.predict_contact(1)
            if prediction is None:
                return
            self.ai_plan = {
                "decided": self.rng.random() >= config["error"],
                "react_at": self.time + config["reaction"],
            }
        if self.time < self.ai_plan["react_at"]:
            return
        dx = abs(self.ball[0] - self.positions[1])
        dy = abs(self.ball[1] - (self.depths[1] - 0.35))
        coming = self.velocity[1] > 0
        hittable = (
            coming and self.ball[1] > 1.0 and dy <= 0.9 and dx <= config["reach"]
            and 0.25 <= self.ball[2] <= 2.6
            and (self.bounce_count >= 1 or self.ball[1] < self.SERVICE_Y)
        )
        if hittable:
            self._ai_return(self.ai_plan["decided"])

    def _ai_return(self, clean: bool) -> None:
        self.ai_due = None
        self.ai_plan = None
        if self.phase != "rally" or self.hitter != 1:
            return
        quality = self.rng.uniform(0.55, 0.95) if clean else self.rng.uniform(0.1, 0.35)
        if clean:
            target_x = self.rng.uniform(-3.5, 3.5)
            depth = self.rng.uniform(7.0, 10.4)
        else:
            choice = self.rng.random()
            target_x = self.rng.choice((-1, 1)) * self.rng.uniform(4.3, 5.4) if choice < 0.5 else self.rng.uniform(-3, 3)
            depth = self.rng.uniform(12.3, 13.4) if choice >= 0.5 else self.rng.uniform(7.0, 10.0)
        travel = 1.45 - quality * 0.3
        self.swing_anim[1] = (self._auto_stroke(1), self.time)
        self.racket_swing_time[1] = self.time
        self._signal("hit", self.ball)
        self.ball[2] = max(0.55, self.ball[2])
        target_y = -depth
        launch_z = (self.BALL_RADIUS - self.ball[2] + 0.5 * self.GRAVITY * travel * travel) / travel
        self.velocity = [(target_x - self.ball[0]) / travel, (target_y - self.ball[1]) / travel, launch_z]
        self._ensure_net_clearance()
        self.last_striker = 1
        self.hitter = 0
        self.bounce_count = 0
        self.last_bounce_side = 0
        self.rally_count = self.time
        self.rally_hits += 1
        self._say("AI odbija • ustaw się i przygotuj zamach.", 1.5)

    # --------------------------------------------------------------- znacznik
    def _update_target(self) -> None:
        """Znacznik na korcie: gdzie człowiek powinien przyjąć piłkę."""
        self.target_marker = None
        if self.phase != "rally":
            return
        player = self.hitter
        if not self.is_human(player):
            return
        prediction = self.contact_predictions[player]
        if prediction is not None:
            self.target_marker = (prediction[0], prediction[1], player)

    # ---------------------------------------------------------------- punkty
    def _award(self, winner: int) -> None:
        if self.mode == "training":
            self._training_reset(self.message or "Kolejna piłka już leci.")
            return
        self.last_point_winner = winner
        self.serve_faults = 0
        reason = self.message
        point_position = self.ball.copy()
        result = self.score.award_point(winner)
        self._signal("win" if self.score.match_winner is not None else "point", point_position)
        self.pending_swings.clear()
        if self.score.match_winner is None:
            self.phase = "point_pause"
            self.phase_timer = 1.6
            self._say(f"{reason} • {result}" if reason else result, 3.2)
        else:
            self.phase = "finished"
            self.message = f"{reason} • Koniec meczu • wygrywa gracz {winner + 1}! Naciśnij R, aby zagrać ponownie."
            self.message_until = self.time + 60.0
        self.velocity = [0.0, 0.0, 0.0]
        self.ball = [self.ball[0], self.ball[1], self.BALL_RADIUS]
        self.ai_due = None
        self.ai_plan = None
        self.target_marker = None

    def grant_demo_point(self, winner: int) -> None:
        """Przyznaje punkt skrótem demonstracyjnym i rozpoczyna kolejną wymianę."""
        if self.mode != "training" and self.phase not in ("finished", "point_pause"):
            self.message = "Punkt demonstracyjny"
            self._award(winner)

    def _training_reset(self, message: str) -> None:
        self.phase = "training_wait"
        self.phase_timer = 1.4
        self.velocity = [0.0, 0.0, 0.0]
        self.ball = [0.0, self.HOME_DEPTH - 1.0, 1.0]
        self.pending_swings.clear()
        self._say(message, 3.0)
        self.ai_due = None
