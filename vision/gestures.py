"""Rozpoznawanie zamachów z punktów MediaPipe Pose.

Moduł nie zależy od OpenCV ani MediaPipe, więc logikę można testować na
syntetycznych sekwencjach punktów. Wszystkie pomiary są wykonywane względem
ciała gracza (środek barków, długość tułowia), dlatego przechylenie tułowia,
przesunięcie sylwetki w kadrze i drżenie obrazu nie zmieniają położenia ręki.

Zamach jest uznawany dopiero po pełnej sekwencji:

1. przygotowanie: ręka dominująca w strefie forehandu, backhandu lub serwisu,
   z widocznym barkiem, łokciem i nadgarstkiem,
2. krótkie utrzymanie tej pozycji (ręka prawie nieruchoma),
3. zdecydowany ruch w oczekiwanym kierunku, w którym przemieszcza się także
   łokieć (całe przedramię, a nie sama dłoń), bez nawrotu kierunku.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math


STROKES = ("forehand", "backhand", "serwis")
STROKE_LABELS = {"forehand": "FOREHAND", "backhand": "BACKHAND", "serwis": "SERWIS"}


@dataclass
class SwingEvent:
    kind: str
    speed: float
    peak_speed: float
    direction: float
    confidence: float
    reach: float
    duration: float


@dataclass
class GestureState:
    """Stan detektora po jednej klatce."""

    phase: str
    label: str
    prepared: str = ""
    hold_progress: float = 0.0
    arm_visibility: float = 0.0
    reject_reason: str = ""
    event: SwingEvent | None = None


class SwingDetector:
    """Maszyna stanów: gotowość → przygotowanie → uzbrojony → zamach → odbicie."""

    # Widoczność barku, łokcia i nadgarstka ręki dominującej (z histerezą).
    VIS_ENTER = 0.55
    VIS_STAY = 0.40
    # Podczas szybkiego ruchu nadgarstek bywa rozmyty i MediaPipe obniża jego
    # pewność; w trakcie zamachu wystarcza niższy próg.
    VIS_STROKE = 0.22
    VIS_LOST_GRACE = 0.18

    HOLD_TIME = 0.20          # s utrzymania pozycji przygotowania
    HOLD_SPEED = 1.5          # tułowia/s: maksymalny ruch ręki podczas utrzymania
    LEAVE_ZONE_GRACE = 0.35   # s poza strefą, zanim przygotowanie wygaśnie
    STROKE_START_SPEED = 2.3  # tułowia/s wzdłuż oczekiwanego kierunku
    STROKE_MIN_PEAK = 3.4     # tułowia/s: minimalna szczytowa prędkość zamachu
    STROKE_MAX_TIME = 0.60
    COOLDOWN = 0.55
    MIN_TRAVEL = {"forehand": 0.85, "backhand": 0.75, "serwis": 0.90}
    MIN_ELBOW_TRAVEL = {"forehand": 0.22, "backhand": 0.18, "serwis": 0.28}
    MIN_CONFIDENCE = 0.45
    FLASH_TIME = 0.8

    def __init__(self, hand: str = "prawa") -> None:
        self.hand = "lewa" if hand == "lewa" else "prawa"
        self.reset()

    # ------------------------------------------------------------------ API
    def set_hand(self, hand: str) -> None:
        hand = "lewa" if hand == "lewa" else "prawa"
        if hand != self.hand:
            self.hand = hand
            self.reset()

    def reset(self) -> None:
        self.state = "idle"
        self.kind = ""
        self.hold_start = 0.0
        self.out_of_zone_since: float | None = None
        self.anchor = (0.0, 0.0, 0.0, 0.0)
        self.anchor_reach = 1.0
        self.stroke: dict | None = None
        self.last_event_time = -10.0
        self.history: deque[tuple[float, float, float, float, float]] = deque(maxlen=14)
        self.scale: float | None = None
        self.dominant_axis = 1.0
        self.visible = False
        self.visibility_lost_at: float | None = None
        self.flash_phase = ""
        self.flash_label = ""
        self.flash_until = 0.0
        self.last_reject_time = -10.0

    def lost(self) -> GestureState:
        """Wywołaj, gdy w klatce nie ma sylwetki."""
        self.state = "idle"
        self.stroke = None
        self.history.clear()
        self.visible = False
        return GestureState("brak", "BRAK SYLWETKI")

    def update(
        self,
        now: float,
        points: dict[str, tuple[float, float]],
        visibility: dict[str, float],
        aspect: float = 4.0 / 3.0,
    ) -> GestureState:
        side = "right" if self.hand == "prawa" else "left"
        other = "left" if side == "right" else "right"
        needed = (
            f"{side}_shoulder", f"{side}_elbow", f"{side}_wrist",
            f"{other}_shoulder", "left_hip", "right_hip",
        )
        if any(name not in points for name in needed):
            return self.lost()

        arm_vis = min(visibility.get(f"{side}_{joint}", 0.0) for joint in ("shoulder", "elbow", "wrist"))
        body_vis = min(visibility.get("left_shoulder", 0.0), visibility.get("right_shoulder", 0.0))
        threshold = self.VIS_STROKE if self.state == "stroke" else self.VIS_STAY if self.visible else self.VIS_ENTER
        self.visible = arm_vis >= threshold and body_vis >= 0.35
        if not self.visible:
            if self.visibility_lost_at is None:
                self.visibility_lost_at = now
            if now - self.visibility_lost_at > self.VIS_LOST_GRACE:
                self.state = "idle"
                self.stroke = None
                self.history.clear()
            return GestureState("ramie", "POKAZ BARK, LOKIEC, NADGARSTEK", arm_visibility=arm_vis)
        self.visibility_lost_at = None

        def corrected(name: str) -> tuple[float, float]:
            x, y = points[name]
            return x * aspect, y

        shoulder = corrected(f"{side}_shoulder")
        other_shoulder = corrected(f"{other}_shoulder")
        elbow = corrected(f"{side}_elbow")
        wrist = corrected(f"{side}_wrist")
        left_hip, right_hip = corrected("left_hip"), corrected("right_hip")
        mid_shoulder = ((shoulder[0] + other_shoulder[0]) * 0.5, (shoulder[1] + other_shoulder[1]) * 0.5)
        mid_hip = ((left_hip[0] + right_hip[0]) * 0.5, (left_hip[1] + right_hip[1]) * 0.5)
        torso = math.hypot(mid_shoulder[0] - mid_hip[0], mid_shoulder[1] - mid_hip[1])
        shoulder_width = math.hypot(shoulder[0] - other_shoulder[0], shoulder[1] - other_shoulder[1])
        raw_scale = max(0.05, torso, shoulder_width * 1.2)
        # Skala zmienia się powoli, żeby drżenie punktów nie zmieniało jednostek.
        self.scale = raw_scale if self.scale is None else self.scale * 0.9 + raw_scale * 0.1
        scale = self.scale

        shoulder_dx = shoulder[0] - other_shoulder[0]
        if abs(shoulder_dx) > 0.25 * scale:
            self.dominant_axis = 1.0 if shoulder_dx > 0 else -1.0
        axis = self.dominant_axis

        # u > 0: strona ręki dominującej, u < 0: przed tułowiem po drugiej stronie.
        u = (wrist[0] - mid_shoulder[0]) / scale * axis
        v = (wrist[1] - mid_shoulder[1]) / scale
        ue = (elbow[0] - mid_shoulder[0]) / scale * axis
        ve = (elbow[1] - mid_shoulder[1]) / scale
        upper = math.hypot(shoulder[0] - elbow[0], shoulder[1] - elbow[1])
        fore = math.hypot(wrist[0] - elbow[0], wrist[1] - elbow[1])
        reach = math.hypot(wrist[0] - shoulder[0], wrist[1] - shoulder[1]) / scale
        extension = (reach * scale) / max(1e-4, upper + fore)

        self.history.append((now, u, v, ue, ve))
        vel_u, vel_v = self._velocity(now)
        speed = math.hypot(vel_u, vel_v)
        zone = self._zone(u, v, ue, ve, reach, extension)

        event = None
        if self.state == "idle":
            if now - self.last_event_time >= self.COOLDOWN and zone and speed < self.HOLD_SPEED:
                self.state = "holding"
                self.kind = zone
                self.hold_start = now
            elif speed > self.STROKE_MIN_PEAK and not zone:
                self._reject(now, "BEZ PRZYGOTOWANIA", rate_limited=True)
        elif self.state == "holding":
            if zone != self.kind or speed > self.HOLD_SPEED * 1.6:
                if speed > self.STROKE_MIN_PEAK:
                    self._reject(now, "TRZYMAJ DLUZEJ")
                self.state = "idle"
            elif now - self.hold_start >= self.HOLD_TIME:
                self.state = "armed"
                self.anchor = (u, v, ue, ve)
                self.anchor_reach = reach
                self.out_of_zone_since = None
        elif self.state == "armed":
            expected = self._expected_direction(self.kind)
            along = vel_u * expected[0] + vel_v * expected[1]
            if along >= self.STROKE_START_SPEED and along >= 0.55 * speed:
                self.state = "stroke"
                self.stroke = {
                    "start": now,
                    "peak": speed,
                    "vis_sum": arm_vis,
                    "frames": 1,
                    "start_screen": (wrist[0], wrist[1]),
                }
            else:
                if zone == self.kind and speed < self.HOLD_SPEED * 1.6:
                    self.out_of_zone_since = None
                    self._extend_anchor(u, v, ue, ve, reach)
                elif self.out_of_zone_since is None:
                    self.out_of_zone_since = now
                elif now - self.out_of_zone_since > self.LEAVE_ZONE_GRACE:
                    self.state = "idle"
        if self.state == "stroke" and self.stroke is not None:
            event = self._advance_stroke(now, u, v, ue, ve, vel_u, vel_v, speed, arm_vis, wrist)

        return self._state(now, arm_vis, event)

    # ------------------------------------------------------------ helpers
    def _velocity(self, now: float) -> tuple[float, float]:
        """Prędkość z regresji liniowej ostatnich ~0,12 s (odporna na drżenie)."""
        recent = [item for item in self.history if now - item[0] <= 0.12]
        if len(recent) < 3:
            # Rzadkie klatki (np. kamera 10 fps): dłuższe okno opóźniałoby
            # wykrycie zatrzymania ręki, więc wystarczą dwie ostatnie próbki.
            recent = list(self.history)[-2:]
        if len(recent) < 2:
            return 0.0, 0.0
        times = [item[0] for item in recent]
        mean_t = sum(times) / len(times)
        denom = sum((t - mean_t) ** 2 for t in times)
        if denom < 1e-6:
            return 0.0, 0.0
        result = []
        for index in (1, 2):
            values = [item[index] for item in recent]
            mean_v = sum(values) / len(values)
            result.append(sum((t - mean_t) * (val - mean_v) for t, val in zip(times, values)) / denom)
        return result[0], result[1]

    @staticmethod
    def _zone(u: float, v: float, ue: float, ve: float, reach: float, extension: float) -> str:
        if v <= -0.55 and ve <= 0.05 and reach >= 0.6:
            return "serwis"
        if u >= 0.55 and -0.45 <= v <= 1.4 and ue >= 0.20 and extension >= 0.55:
            return "forehand"
        if u <= -0.20 and -0.45 <= v <= 1.4 and ue <= 0.35:
            return "backhand"
        return ""

    @staticmethod
    def _expected_direction(kind: str) -> tuple[float, float]:
        if kind == "forehand":
            return (-1.0, 0.0)
        if kind == "backhand":
            return (1.0, 0.0)
        return (0.0, 1.0)

    def _extend_anchor(self, u: float, v: float, ue: float, ve: float, reach: float) -> None:
        au, av, aue, ave = self.anchor
        if (self.kind == "forehand" and u > au) or (self.kind == "backhand" and u < au) or (
            self.kind == "serwis" and v < av
        ):
            self.anchor = (u, v, ue, ve)
            self.anchor_reach = reach

    def _travel(self, u: float, v: float, ue: float, ve: float) -> tuple[float, float, bool]:
        au, av, aue, ave = self.anchor
        if self.kind == "forehand":
            return au - u, aue - ue, u <= 0.05
        if self.kind == "backhand":
            return u - au, ue - aue, u >= 0.30
        return v - av, ve - ave, v >= -0.05

    def _advance_stroke(self, now, u, v, ue, ve, vel_u, vel_v, speed, arm_vis, wrist) -> SwingEvent | None:
        stroke = self.stroke
        stroke["peak"] = max(stroke["peak"], speed)
        stroke["vis_sum"] += arm_vis
        stroke["frames"] += 1
        elapsed = now - stroke["start"]
        expected = self._expected_direction(self.kind)
        along = vel_u * expected[0] + vel_v * expected[1]
        travel, elbow_travel, crossed = self._travel(u, v, ue, ve)
        minimum = self.MIN_TRAVEL[self.kind]
        min_elbow = self.MIN_ELBOW_TRAVEL[self.kind]

        if along < -1.2:
            self._finish_without_hit(now, "MACHNIECIE TAM I Z POWROTEM")
            return None
        complete = (
            travel >= minimum
            and crossed
            and elbow_travel >= min_elbow
            and stroke["peak"] >= self.STROKE_MIN_PEAK
        )
        if complete:
            mean_vis = stroke["vis_sum"] / stroke["frames"]
            shape = min(1.0, travel / (minimum * 1.4)) * 0.5 + min(1.0, elbow_travel / (min_elbow * 2.0)) * 0.5
            confidence = max(0.0, min(1.0, 0.55 * min(1.0, mean_vis / 0.8) + 0.45 * shape))
            if confidence < self.MIN_CONFIDENCE:
                self._finish_without_hit(now, "NIEPEWNY ODCZYT RAMIENIA")
                return None
            dx = wrist[0] - stroke["start_screen"][0]
            dy = wrist[1] - stroke["start_screen"][1]
            direction = max(-1.0, min(1.0, dx / max(1e-4, abs(dx) + abs(dy))))
            event = SwingEvent(
                kind=self.kind,
                speed=max(0.0, min(5.0, stroke["peak"] / 2.4)),
                peak_speed=stroke["peak"],
                direction=direction,
                confidence=confidence,
                reach=self.anchor_reach,
                duration=elapsed,
            )
            self.last_event_time = now
            self.state = "idle"
            self.stroke = None
            self._flash(now, "odbicie", STROKE_LABELS[event.kind])
            return event
        stalled = elapsed > 0.12 and speed < 1.0
        if elapsed > self.STROKE_MAX_TIME or stalled:
            if travel < minimum or not crossed:
                reason = "ZA KROTKI ZAMACH"
            elif elbow_travel < min_elbow:
                reason = "RUSZ CALYM PRZEDRAMIENIEM"
            else:
                reason = "ZA WOLNO"
            self._finish_without_hit(now, reason)
        return None

    def _finish_without_hit(self, now: float, reason: str) -> None:
        self.state = "idle"
        self.stroke = None
        self._reject(now, reason)

    def _reject(self, now: float, reason: str, rate_limited: bool = False) -> None:
        if rate_limited and now - self.last_reject_time < 1.2:
            return
        self.last_reject_time = now
        self._flash(now, "odrzucony", reason)

    def _flash(self, now: float, phase: str, label: str) -> None:
        self.flash_phase = phase
        self.flash_label = label
        self.flash_until = now + self.FLASH_TIME

    def _state(self, now: float, arm_vis: float, event: SwingEvent | None) -> GestureState:
        kind_label = STROKE_LABELS.get(self.kind, "")
        if event is not None:
            return GestureState("odbicie", STROKE_LABELS[event.kind], event.kind, 1.0, arm_vis, event=event)
        if self.state == "holding":
            progress = 0.0 if self.HOLD_TIME <= 0 else min(1.0, (now - self.hold_start) / self.HOLD_TIME)
            return GestureState("przygotowanie", f"TRZYMAJ: {kind_label}", self.kind, progress, arm_vis)
        if self.state == "armed":
            return GestureState("uzbrojony", f"GOTOWY: {kind_label}", self.kind, 1.0, arm_vis)
        if self.state == "stroke":
            return GestureState("zamach", f"ZAMACH: {kind_label}", self.kind, 1.0, arm_vis)
        if now < self.flash_until:
            reason = self.flash_label if self.flash_phase == "odrzucony" else ""
            return GestureState(self.flash_phase, self.flash_label, "", 0.0, arm_vis, reject_reason=reason)
        return GestureState("gotowosc", "GOTOWOSC", "", 0.0, arm_vis)
