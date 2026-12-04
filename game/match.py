"""Pętla meczu, ruch pomocniczy zawodnika, zamachy i fizyka piłki."""

from __future__ import annotations

import math
import random

from rules.tennis import TennisScore


DIFFICULTY = {
    "łatwy": {"reaction": 0.46, "speed": 4.0, "error": 0.27, "reach": 2.55},
    "normalny": {"reaction": 0.31, "speed": 5.4, "error": 0.16, "reach": 2.85},
    "trudny": {"reaction": 0.20, "speed": 6.8, "error": 0.09, "reach": 3.12},
    "ekspert": {"reaction": 0.12, "speed": 8.0, "error": 0.055, "reach": 3.38},
}


class TennisMatch:
    """Sterowanie meczu; odbicie gracza zachodzi wyłącznie po zdarzeniu zamachu."""

    GRAVITY = 9.81
    COURT_X = 5.48
    BASELINE_Y = 10.97

    SERVE_POWER = {
        "control": {"pace": 0.82, "spread": 0.08},
        "balanced": {"pace": 1.0, "spread": 0.24},
        "power": {"pace": 1.18, "spread": 0.58},
    }

    def __init__(self, mode: str = "ai", difficulty: str = "normalny", serve_power: str = "balanced"):
        self.mode = mode
        self.difficulty = difficulty if difficulty in DIFFICULTY else "normalny"
        self.serve_power = serve_power if serve_power in self.SERVE_POWER else "balanced"
        self.rng = random.Random()
        self.reset()

    def reset(self) -> None:
        self.score = TennisScore()
        self.positions = [0.0, 0.0]
        self.depths = [-8.9, 8.9]
        self.ball = [0.0, -8.8, 2.25]
        self.velocity = [0.0, 0.0, 0.0]
        self.phase = "training_wait" if self.mode == "training" else "serve"
        self.message = "Stań przed kamerą i przygotuj się do serwisu." if self.mode != "training" else "Trening: za chwilę poleci piłka. Odbij ją zamachem."
        self.message_until = 5.0
        self.phase_timer = 0.9 if self.mode == "training" else 0.75
        self.serve_faults = 0
        self.serve_in_flight = False
        self.last_striker: int | None = None
        self.hitter = 0
        self.bounce_count = 0
        self.last_bounce_side = 0
        self.ai_due: float | None = None
        self.racket_angles = [0.0, 0.0]
        self.racket_swing_time = [0.0, 0.0]
        self.time = 0.0
        self.rally_count = 0
        self.target_marker: tuple[float, int] | None = None
        self.last_contact_quality: float | None = None
        self.last_point_winner: int | None = None
        self.event_serial = 0
        self.visual_event: tuple[int, str, tuple[float, float, float]] | None = None

    def _signal(self, kind: str, position: list[float] | None = None) -> None:
        point = position if position is not None else self.ball
        self.event_serial += 1
        self.visual_event = (self.event_serial, kind, (float(point[0]), float(point[1]), float(point[2])))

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

    def update(self, dt: float, player_inputs: list[float], swings: dict[int, dict], now: float, depth_inputs: list[float] | None = None) -> None:
        dt = min(max(dt, 0.0), 0.05)
        self.time += dt
        self._move_players(player_inputs, depth_inputs or [0.0, 0.0], dt)
        for player, event in swings.items():
            if player in (0, 1):
                self._handle_swing(player, event)

        if self.phase == "training_wait":
            self.phase_timer -= dt
            if self.phase_timer <= 0:
                self._feed_training_ball()
        elif self.phase == "point_pause":
            self.phase_timer -= dt
            if self.phase_timer <= 0 and self.score.match_winner is None:
                self.phase = "serve"
                self.phase_timer = 0.0
                self.message = f"Serwuje gracz {self.server + 1} • {self.score.service_court}"
        elif self.phase == "serve":
            self.phase_timer -= dt
            if self.mode == "ai" and self.server == 1 and self.phase_timer <= 0:
                self._ai_serve()
        elif self.phase == "rally":
            self._physics(dt)
            if self.mode == "ai" and self.hitter == 1 and self.ai_due is not None and self.time >= self.ai_due:
                self._ai_return()
            if self.mode == "training" and self.phase == "rally" and self.time - self.rally_count > 8.0:
                self._training_reset("Piłka minęła kort. Przygotuj się do następnej.")

        if self.score.match_winner is not None:
            self.message = f"Koniec meczu • wygrywa gracz {self.score.match_winner + 1}! Naciśnij R, aby zagrać ponownie."
        if self.time > self.message_until and self.phase == "rally":
            self.message = ""
        for i in range(2):
            elapsed = self.time - self.racket_swing_time[i]
            self.racket_angles[i] = math.sin(min(1.0, elapsed / 0.42) * math.pi) * 68 if elapsed < 0.42 else 0.0

    def _move_players(self, inputs: list[float], depth_inputs: list[float], dt: float) -> None:
        config = DIFFICULTY[self.difficulty]
        for player in range(2):
            manual = max(-5.0, min(5.0, inputs[player] if player < len(inputs) else 0.0))
            target = manual
            side = -1 if player == 0 else 1
            incoming_for_player = (
                self.phase == "rally"
                and self.hitter == player
                and self.velocity[1] * side > 0.1
            )
            auto_depth_target = None
            if incoming_for_player:
                auto_depth_target = side * 7.0
                flight_time = max(0.0, min(1.15, (auto_depth_target - self.ball[1]) / self.velocity[1]))
                auto_x = self.ball[0] + self.velocity[0] * flight_time
                auto_x = max(-4.8, min(4.8, auto_x))
                if self.mode == "ai" and player == 1:
                    target = auto_x
                elif self.mode == "training" and player == 1:
                    # The avatar tracks an incoming ball while body movement
                    # still lets the player choose a different position.
                    target = manual * 0.42 + auto_x * 0.58
            elif self.phase == "rally" and self.hitter == player and self.mode == "training" and player == 1:
                target = self.ball[0]
            target = max(-4.8, min(4.8, target))
            speed = config["speed"] if self.mode == "ai" and player == 1 else 6.6 if incoming_for_player else 5.6
            difference = target - self.positions[player]
            self.positions[player] = max(-4.8, min(4.8, self.positions[player] + max(-speed * dt, min(speed * dt, difference))))
            depth_manual = max(-1.0, min(1.0, depth_inputs[player] if player < len(depth_inputs) else 0.0))
            manual_depth_target = (-8.9 if player == 0 else 8.9) + depth_manual * 1.3
            if incoming_for_player and auto_depth_target is not None:
                depth_target = (
                    auto_depth_target if self.mode == "ai" and player == 1
                    else manual_depth_target * 0.42 + auto_depth_target * 0.58
                    if self.mode == "training" and player == 1
                    else manual_depth_target
                )
            else:
                depth_target = manual_depth_target
            depth_limit = (-10.3, -5.1) if player == 0 else (5.1, 10.3)
            depth_target = max(depth_limit[0], min(depth_limit[1], depth_target))
            depth_difference = depth_target - self.depths[player]
            self.depths[player] += max(-4.3 * dt, min(4.3 * dt, depth_difference))

    def _handle_swing(self, player: int, event: dict) -> None:
        shot_type = str(event.get("type", "forehand"))
        speed = max(0.0, min(5.0, float(event.get("speed", 2.7))))
        direction = max(-1.0, min(1.0, float(event.get("direction", 0.0))))
        reach_multiplier = max(0.72, min(1.35, float(event.get("reach", 1.0))))
        self.racket_swing_time[player] = self.time

        if self.score.match_winner is not None:
            return
        if self.mode == "training" and player == 0 and shot_type == "serwis":
            self._training_serve(speed, direction)
            return
        if self.mode == "training" and self.phase == "training_wait":
            if shot_type == "serwis" or shot_type == "manual":
                self._training_serve(speed, direction)
            return
        if self.phase == "serve":
            if player != self.server:
                return
            if self.mode == "ai" and player == 1:
                return
            if self.mode == "local" and speed < 1.15:
                self.message = "Serwis za sĹ‚aby â€˘ unieĹ› rakietÄ™ i zamachnij siÄ™ szybciej."
                self.message_until = self.time + 1.8
                return
            # Any detected fast swing starts the serve when the human is serving.
            # Pose classification can call an overhead serve a forehand/backhand
            # if the wrist drops below the shoulder on the impact frame.
            self._serve(player, speed, direction, human=self.mode != "ai")
            return
        if self.phase != "rally" or player != self.hitter:
            return
        self._player_return(player, shot_type, speed, direction, reach_multiplier)

    def _serve(self, player: int, speed: float, direction: float, human: bool = False) -> None:
        server_side = -1 if player == 0 else 1
        receiver_side = -server_side
        deuce_x = (1 if player == 0 else -1) * (1 if self.score.service_court == "deuce" else -1)
        tuning = self.SERVE_POWER[self.serve_power] if human else self.SERVE_POWER["balanced"]
        adjusted_speed = speed * tuning["pace"]
        target_x = deuce_x * 2.35 + direction * 1.15 + self.rng.uniform(-tuning["spread"], tuning["spread"])
        quality = max(0.25, min(1.0, adjusted_speed / 4.2))
        target_y = receiver_side * (5.0 + quality * 0.55)
        start_x = self.positions[player] + (0.25 if player == 0 else -0.25)
        flight = 1.66 - quality * 0.43
        self.ball = [start_x, server_side * 8.8, 2.2]
        self._signal("hit", self.ball)
        launch_z = (0.19 - self.ball[2] + 0.5 * self.GRAVITY * flight * flight) / flight
        self.velocity = [(target_x - start_x) / flight, (target_y - self.ball[1]) / flight, launch_z]
        self.phase = "rally"
        self.serve_in_flight = True
        self.last_striker = player
        self.hitter = 1 - player
        self.bounce_count = 0
        self.last_bounce_side = 0
        self.ai_due = None
        self.rally_count = self.time
        self.message = "Serwis! Piłka leci na ukośne pole."
        self.message_until = self.time + 1.7

    def _ai_serve(self) -> None:
        difficulty = DIFFICULTY[self.difficulty]
        if self.rng.random() < difficulty["error"] * 0.3:
            self.serve_faults += 1
            if self.serve_faults >= 2:
                self.message = "Podwójny błąd serwisowy AI • punkt dla Ciebie."
                self._award(0)
            else:
                self.message = "Błąd serwisowy AI • drugi serwis."
                self.phase_timer = 0.8
            self.message_until = self.time + 2.2
            return
        self._serve(1, 3.2, self.rng.uniform(-0.4, 0.4))

    def _training_serve(self, speed: float, direction: float) -> None:
        start_x = self.positions[0]
        self.ball = [start_x, -8.6, 2.1]
        self._signal("hit", self.ball)
        quality = max(0.18, min(1.0, speed / 4.2))
        travel = 1.58 - quality * 0.24
        target_x = max(-4.2, min(4.2, start_x + direction * 2.2))
        target_y = 7.0
        self.velocity = [(target_x - start_x) / travel, (target_y - self.ball[1]) / travel, (0.19 - self.ball[2] + 0.5 * self.GRAVITY * travel * travel) / travel]
        self.phase = "rally"
        self.serve_in_flight = False
        self.last_striker = 0
        self.hitter = 1
        self.bounce_count = 0
        self.rally_count = self.time
        self.last_contact_quality = quality
        self.message = self._shot_feedback("serwis", quality, speed) + " • serwis treningowy."
        self.message_until = self.time + 3.0

    def _feed_training_ball(self) -> None:
        self.ball = [self.rng.uniform(-2.6, 2.6), 8.2, 2.5]
        self.velocity = [self.rng.uniform(-1.8, 1.8), -14.2, 1.3]
        self.phase = "rally"
        self.serve_in_flight = False
        self.last_striker = 1
        self.hitter = 0
        self.bounce_count = 0
        self.ai_due = None
        self.rally_count = self.time
        self.message = "Piłka treningowa • przygotuj zamach."
        self.message_until = self.time + 2.8

    def _player_return(self, player: int, shot_type: str, speed: float, direction: float, reach_multiplier: float = 1.0) -> None:
        side = -1 if player == 0 else 1
        incoming = self.velocity[1] * side > 0.0 and self.ball[1] * side > 0.0
        if self.mode == "local" and shot_type != "manual" and speed < 1.25:
            self._signal("miss")
            self.message = "Za lekki zamach â€˘ uderz piĹ‚kÄ™ wyraĹşniej."
            self.message_until = self.time + 1.8
            return
        if not incoming:
            self._signal("miss")
            self.message = "Za wcześnie • poczekaj, aż piłka przejdzie na Twoją stronę."
            self.message_until = self.time + 1.8
            return
        dx = abs(self.ball[0] - self.positions[player])
        y = abs(self.ball[1])
        if y > self.BASELINE_Y + 0.2 or y < 0.45:
            self._signal("miss")
            self.message = "Za późno • piłka minęła strefę odbicia."
            self.message_until = self.time + 1.8
            return
        if self.ball[2] > 4.25 or self.ball[2] < 0.18:
            self._signal("miss")
            self.message = "Piłka poza zasięgiem wysokości • ustaw się do następnej."
            self.message_until = self.time + 1.8
            return
        reach = (
            3.7 if shot_type == "manual"
            else 2.1 * reach_multiplier if self.mode == "local"
            else 3.35 * reach_multiplier
        )
        if dx > reach:
            self._signal("miss")
            self.message = (
                "Za daleko • przechyl się w stronę piłki i ustaw postać."
                if self.mode == "local"
                else "Za daleko • postać biegnie do piłki, zrób krok w jej stronę."
            )
            self.message_until = self.time + 2.0
            return

        player_y_distance = abs(self.ball[1] - self.depths[player])
        if player_y_distance > 5.8:
            self._signal("miss")
            self.message = "Za daleko w przód lub w tył • przesuń się do piłki."
            self.message_until = self.time + 1.8
            return
        timing = max(0.0, 1.0 - player_y_distance / 6.0)
        height = max(0.0, 1.0 - abs(self.ball[2] - 1.65) / 2.75)
        reach_quality = max(0.0, 1.0 - dx / reach)
        speed_quality = max(0.25, min(1.0, speed / (3.2 if shot_type != "manual" else 2.7)))
        quality = max(0.0, min(1.0, 0.42 * timing + 0.28 * height + 0.20 * reach_quality + 0.10 * speed_quality))
        if shot_type != "manual":
            quality *= max(0.32, min(1.0, (speed - 0.9) / 3.0))
        self.last_contact_quality = quality
        if quality < 0.12:
            self._signal("miss")
            self.message = "Zamach za słaby lub spóźniony • piłka nie trafiła w rakietę."
            self.message_until = self.time + 2.0
            return

        type_bias = 0.42 if shot_type == "forehand" else -0.42 if shot_type == "backhand" else 0.0
        target_x = -self.ball[0] * 0.38 + direction * 3.1 + type_bias
        target_x = max(-4.55, min(4.55, target_x))
        target_side = -side
        target_y = target_side * 7.35
        travel = max(1.04, min(1.66, 1.68 - quality * 0.43 - speed * 0.035))
        launch_z = (0.19 - self.ball[2] + 0.5 * self.GRAVITY * travel * travel) / travel
        self.velocity = [(target_x - self.ball[0]) / travel, (target_y - self.ball[1]) / travel, launch_z]
        self.ball[2] = max(0.45, self.ball[2])
        self._signal("hit", self.ball)
        self.phase = "rally"
        self.serve_in_flight = False
        self.last_striker = player
        self.hitter = 1 - player
        self.bounce_count = 0
        self.ai_due = None
        self.rally_count = self.time
        self.message = self._shot_feedback(shot_type, quality, speed)
        self.message_until = self.time + 2.3
        self.racket_swing_time[player] = self.time

    @staticmethod
    def _shot_feedback(shot_type: str, quality: float, speed: float) -> str:
        side = {"forehand": "Forehand", "backhand": "Backhand", "serwis": "Serwis", "manual": "Odbicie"}.get(shot_type, "Odbicie")
        quality_word = "czysto!" if quality >= 0.72 else "w grze" if quality >= 0.4 else "słabo" 
        power_word = "mocne" if speed >= 3.1 else "lekkie"
        return f"{side} • {quality_word} • {power_word} uderzenie"

    def _physics(self, dt: float) -> None:
        previous = self.ball.copy()
        self.velocity[2] -= self.GRAVITY * dt
        for axis in range(3):
            self.ball[axis] += self.velocity[axis] * dt

        crossed_net = previous[1] * self.ball[1] < 0
        if crossed_net:
            if min(previous[2], self.ball[2]) < 1.06:
                if self.serve_in_flight:
                    if self._predicted_serve_valid():
                        self._serve_let()
                    else:
                        self._serve_fault("Serwis dotknął siatki i poleciał poza polem serwisowym.")
                else:
                    winner = 1 - (self.last_striker if self.last_striker is not None else 0)
                    self.message = "Siatka • punkt dla przeciwnika."
                    self._award(winner)
                return

        if previous[2] > 0.19 and self.ball[2] <= 0.19 and self.velocity[2] < 0:
            if abs(self.ball[0]) > self.COURT_X or abs(self.ball[1]) > self.BASELINE_Y:
                self._ball_out()
                return
            self.ball[2] = 0.19
            self.velocity[2] *= -0.68
            if abs(self.velocity[2]) < 1.5:
                self.velocity[2] = 0.0
            side = 1 if self.ball[1] > 0 else -1
            self.last_bounce_side = side
            self.bounce_count += 1
            if self.serve_in_flight:
                if self._valid_service_bounce(side):
                    self.serve_in_flight = False
                    self.serve_faults = 0
                    self.bounce_count = 1
                    self.hitter = 1 - (self.last_striker if self.last_striker is not None else 0)
                    self.ai_due = self.time + DIFFICULTY[self.difficulty]["reaction"] if self.mode == "ai" and self.hitter == 1 else None
                    self.message = "Prawidłowy serwis • odbij piłkę!"
                    self.message_until = self.time + 1.8
                else:
                    self._serve_fault("Błąd serwisowy • piłka poza ukośnym polem.")
                    return
            elif self.last_striker is not None and side == (-1 if self.last_striker == 0 else 1):
                self.message = "Piłka spadła po Twojej stronie."
                self._award(1 - self.last_striker)
                return
            elif self.bounce_count >= 2:
                if self.mode == "training":
                    self._signal("miss")
                    self._training_reset("Drugi kozioł • przygotuj się do następnej piłki.")
                else:
                    winner = self.last_striker if self.last_striker is not None else 1 - self.hitter
                    self.message = f"Drugi kozioł • punkt dla gracza {winner + 1}."
                    self._award(winner)
                return
            elif self.mode == "ai" and self.hitter == 1:
                self.ai_due = self.time + DIFFICULTY[self.difficulty]["reaction"]

        self._update_target()

    def _valid_service_bounce(self, side: int) -> bool:
        server = self.last_striker if self.last_striker is not None else 0
        receiver_side = 1 if server == 0 else -1
        desired_x = (1 if server == 0 else -1) * (1 if self.score.service_court == "deuce" else -1)
        return (
            side == receiver_side
            and 0.25 < abs(self.ball[1]) < 5.96
            and 0.32 < abs(self.ball[0]) < 4.13
            and self.ball[0] * desired_x > 0
        )

    def _predicted_serve_valid(self) -> bool:
        """Sprawdza, czy serwis po letcie spadłby w ukośnym polu serwisowym."""
        vz = self.velocity[2]
        flight = (vz + math.sqrt(vz * vz + 2.0 * self.GRAVITY * max(0.0, self.ball[2] - 0.19))) / self.GRAVITY
        landing_x = self.ball[0] + self.velocity[0] * flight
        landing_y = self.ball[1] + self.velocity[1] * flight
        server = self.last_striker if self.last_striker is not None else self.server
        receiver_side = 1 if server == 0 else -1
        desired_x = (1 if server == 0 else -1) * (1 if self.score.service_court == "deuce" else -1)
        return (
            landing_y * receiver_side > 0.25
            and abs(landing_y) < 5.96
            and 0.32 < abs(landing_x) < 4.13
            and landing_x * desired_x > 0
        )

    def _serve_fault(self, reason: str) -> None:
        player = self.last_striker if self.last_striker is not None else self.server
        if self.mode == "training":
            self._signal("miss")
            self._training_reset(reason + " Spróbuj ponownie.")
            return
        self.serve_faults += 1
        if self.serve_faults >= 2:
            self.message = "Podwójny błąd serwisowy • punkt dla odbierającego."
            self.message_until = self.time + 2.5
            self._award(1 - player)
        else:
            self._signal("miss")
            self.message = reason + " Drugi serwis."
            self.message_until = self.time + 2.2
            self.phase = "serve"
            self.phase_timer = 0.9
            self.serve_in_flight = False
            self.velocity = [0.0, 0.0, 0.0]
            self.ball = [self.positions[player], (-1 if player == 0 else 1) * 8.8, 2.2]

    def _serve_let(self) -> None:
        """Serwis dotknął siatki: powtórka tego samego serwisu bez doliczania błędu."""
        player = self.last_striker if self.last_striker is not None else self.server
        self._signal("let")
        self.message = "Let • serwis dotknął siatki, powtórz serwis."
        self.message_until = self.time + 2.2
        self.phase = "serve"
        self.phase_timer = 0.75
        self.serve_in_flight = False
        self.velocity = [0.0, 0.0, 0.0]
        self.ball = [self.positions[player], (-1 if player == 0 else 1) * 8.8, 2.2]

    def _ball_out(self) -> None:
        if self.mode == "training":
            self._signal("miss")
            self._training_reset("Poza kortem • spróbuj zmienić kierunek zamachu.")
            return
        if self.serve_in_flight:
            self._serve_fault("Serwis poza kortem.")
            return
        winner = 1 - self.last_striker if self.last_striker is not None else 1 - self.hitter
        self.message = f"Piłka poza kortem • punkt dla gracza {winner + 1}."
        self._award(winner)

    def _ai_return(self) -> None:
        self.ai_due = None
        if self.phase != "rally" or self.hitter != 1:
            return
        config = DIFFICULTY[self.difficulty]
        side = 1
        dx = abs(self.ball[0] - self.positions[1])
        if self.rng.random() < config["error"] or dx > config["reach"] + 0.45 or self.ball[2] > 4.4:
            self._signal("miss")
            self.message = "AI nie zdążyło do piłki • punkt dla Ciebie!"
            self._award(0)
            return
        quality = max(0.38, min(0.96, 0.91 - dx * 0.13 - self.rng.random() * 0.22))
        target_x = self.rng.uniform(-4.35, 4.35)
        travel = 1.34
        self._signal("hit", self.ball)
        self.ball[2] = max(0.55, self.ball[2])
        target_y = -7.35
        launch_z = (0.19 - self.ball[2] + 0.5 * self.GRAVITY * travel * travel) / travel
        self.velocity = [(target_x - self.ball[0]) / travel, (target_y - self.ball[1]) / travel, launch_z]
        self.last_striker = 1
        self.hitter = 0
        self.bounce_count = 0
        self.rally_count = self.time
        self.message = "AI odbija • przygotuj zamach."
        self.message_until = self.time + 1.5

    def _update_target(self) -> None:
        self.target_marker = None
        if self.mode == "ai" and self.hitter == 1:
            self.target_marker = (max(-4.7, min(4.7, self.ball[0] + self.velocity[0] * 0.4)), 1)
        elif self.mode in ("ai", "local") and self.hitter == 0:
            self.target_marker = (max(-4.7, min(4.7, self.ball[0] + self.velocity[0] * 0.35)), 0)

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
        if self.score.match_winner is None:
            self.phase = "point_pause"
            self.phase_timer = 1.25
            self.message = f"{reason} • {result} • {self.score.score_text()}" if reason else f"{result} • {self.score.score_text()}"
            self.message_until = self.time + 3.4
        else:
            self.phase = "finished"
            self.message = f"{reason} • Koniec meczu • wygrywa gracz {winner + 1}! Naciśnij R, aby zagrać ponownie."
            self.message_until = self.time + 60.0
        self.velocity = [0.0, 0.0, 0.0]
        self.ball = [0.0, 0.0, 0.3]
        self.ai_due = None
        self.target_marker = None

    def grant_demo_point(self, winner: int) -> None:
        """Przyznaje punkt skrótem demonstracyjnym i rozpoczyna kolejną wymianę."""
        if self.mode != "training" and self.phase not in ("finished", "point_pause"):
            self.message = "Punkt demonstracyjny"
            self._award(winner)

    def _training_reset(self, message: str) -> None:
        self.phase = "training_wait"
        self.phase_timer = 1.3
        self.velocity = [0.0, 0.0, 0.0]
        self.ball = [0.0, 8.3, 0.3]
        self.message = message
        self.message_until = self.time + 3.0
        self.ai_due = None
