"""Wątkowe śledzenie pozy MediaPipe z buforem najnowszej klatki.

Analiza zawsze odbywa się na obrazie nielustrzanym (po ewentualnym obrocie
180°), więc etykiety lewej i prawej strony ciała z MediaPipe odpowiadają
anatomii gracza. Lustrzane odbicie dotyczy tylko podglądu i współrzędnych
ekranowych używanych przez grę. Obraz ani punkty ciała nie są zapisywane.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
import threading
import time
import traceback
from typing import Any

from .gestures import STROKE_LABELS, SwingDetector


@dataclass
class PoseSample:
    player: int
    timestamp: float
    center_x: float
    center_y: float
    torso_height: float
    confidence: float
    landmarks: dict[str, tuple[float, float]] = field(default_factory=dict)
    visibility: dict[str, float] = field(default_factory=dict)
    phase: str = "brak"
    phase_label: str = "BRAK SYLWETKI"
    prepared: str = ""
    hold_progress: float = 0.0
    arm_visibility: float = 0.0
    reject_reason: str = ""
    swing_id: int = 0
    swing_type: str = ""
    swing_speed: float = 0.0
    swing_direction: float = 0.0
    swing_confidence: float = 0.0
    swing_reach: float = 1.0


@dataclass
class CameraSnapshot:
    camera_id: int
    status: str = "oczekiwanie"
    error: str = ""
    image: Any = None
    samples: dict[int, PoseSample] = field(default_factory=dict)
    timestamp: float = 0.0
    fps: float = 0.0
    players: tuple[int, ...] = ()
    frame_id: int = 0


class _LowPass:
    def __init__(self):
        self.value: float | None = None

    def apply(self, value: float, alpha: float) -> float:
        if self.value is None:
            self.value = value
        else:
            self.value = alpha * value + (1.0 - alpha) * self.value
        return self.value


class _OneEuro:
    """Filtr One Euro: mocno wygładza bezruch, szybko podąża za zamachem."""

    def __init__(self, min_cutoff: float = 1.4, beta: float = 2.5, derivative_cutoff: float = 1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.derivative_cutoff = derivative_cutoff
        self.signal = _LowPass()
        self.derivative = _LowPass()
        self.previous_raw: float | None = None
        self.previous_time: float | None = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def apply(self, value: float, now: float) -> float:
        if self.previous_time is None or self.previous_raw is None:
            self.previous_time = now
            self.previous_raw = value
            return self.signal.apply(value, 1.0)
        dt = max(0.001, min(0.2, now - self.previous_time))
        raw_derivative = (value - self.previous_raw) / dt
        derivative = self.derivative.apply(raw_derivative, self._alpha(self.derivative_cutoff, dt))
        cutoff = self.min_cutoff + self.beta * abs(derivative)
        filtered = self.signal.apply(value, self._alpha(cutoff, dt))
        self.previous_time = now
        self.previous_raw = value
        return filtered


LANDMARK_NAMES = {
    "nose": 0,
    "left_shoulder": 11,
    "right_shoulder": 12,
    "left_elbow": 13,
    "right_elbow": 14,
    "left_wrist": 15,
    "right_wrist": 16,
    "left_hip": 23,
    "right_hip": 24,
    "left_knee": 25,
    "right_knee": 26,
    "left_ankle": 27,
    "right_ankle": 28,
}
ARM_JOINTS = ("shoulder", "elbow", "wrist")
SKELETON_CONNECTIONS = (
    ("left_shoulder", "right_shoulder"),
    ("left_shoulder", "left_hip"),
    ("right_shoulder", "right_hip"),
    ("left_hip", "right_hip"),
    ("left_hip", "left_knee"),
    ("left_knee", "left_ankle"),
    ("right_hip", "right_knee"),
    ("right_knee", "right_ankle"),
    ("left_shoulder", "left_elbow"),
    ("left_elbow", "left_wrist"),
    ("right_shoulder", "right_elbow"),
    ("right_elbow", "right_wrist"),
)
# Kolory w BGR (OpenCV): gracz 1 turkusowy, gracz 2 koralowy, ręka dominująca cytrynowa.
PLAYER_COLORS = ((191, 238, 72), (88, 129, 239))
DOMINANT_COLOR = (74, 216, 246)
INK_BGR = (64, 60, 7)
CREAM_BGR = (216, 244, 255)


def _visibility_color(value: float) -> tuple[int, int, int]:
    if value >= 0.6:
        return (110, 222, 92)
    if value >= 0.4:
        return (60, 170, 250)
    return (70, 70, 235)


def draw_pose_overlay(cv2, image, sample: PoseSample | None, player: int, hand: str,
                      region: tuple[float, float] = (0.0, 1.0)) -> None:
    """Rysuje czytelny szkielet, stan zamachu i widoczność stawów ramienia.

    Linie są grube i obrysowane ciemnym konturem, bo podgląd w HUD jest
    zmniejszany kilkukrotnie. Ręka dominująca jest wyróżniona na cytrynowo.
    """
    height, width = image.shape[:2]
    color = PLAYER_COLORS[player % len(PLAYER_COLORS)]
    left_px = int(region[0] * width)
    right_px = int(region[1] * width)
    banner_w = min(right_px - left_px - 12, 400)
    bx = left_px + 6
    if sample is None:
        cv2.rectangle(image, (bx, 6), (bx + banner_w, 56), INK_BGR, -1)
        cv2.rectangle(image, (bx, 6), (bx + 12, 56), color, -1)
        cv2.putText(image, f"G{player + 1}  STAN W KADRZE", (bx + 22, 42),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.95, CREAM_BGR, 2, cv2.LINE_AA)
        return

    points = sample.landmarks
    vis = sample.visibility
    dominant = "right" if hand == "prawa" else "left"

    def px(name: str) -> tuple[int, int]:
        x, y = points[name]
        return int(x * width), int(y * height)

    # Wypełniony tułów ułatwia ocenę, czy sylwetka jest w kadrze.
    torso_names = ("left_shoulder", "right_shoulder", "right_hip", "left_hip")
    if all(name in points and vis.get(name, 0.0) >= 0.3 for name in torso_names):
        import numpy as np

        overlay = image.copy()
        polygon = np.array([px(name) for name in torso_names], dtype=np.int32)
        cv2.fillPoly(overlay, [polygon], color)
        cv2.addWeighted(overlay, 0.22, image, 0.78, 0, dst=image)

    for start, end in SKELETON_CONNECTIONS:
        if start not in points or end not in points:
            continue
        if vis.get(start, 0.0) < 0.3 or vis.get(end, 0.0) < 0.3:
            continue
        is_dominant = start.startswith(dominant) and end.startswith(dominant) and "hip" not in start + end
        thickness = 9 if is_dominant else 6
        cv2.line(image, px(start), px(end), INK_BGR, thickness + 5, cv2.LINE_AA)
        cv2.line(image, px(start), px(end), DOMINANT_COLOR if is_dominant else color, thickness, cv2.LINE_AA)

    if "nose" in points and vis.get("nose", 0.0) >= 0.3 and "left_shoulder" in points and "right_shoulder" in points:
        ls, rs = px("left_shoulder"), px("right_shoulder")
        radius = max(10, int(math.hypot(ls[0] - rs[0], ls[1] - rs[1]) * 0.32))
        cv2.circle(image, px("nose"), radius, INK_BGR, 7, cv2.LINE_AA)
        cv2.circle(image, px("nose"), radius, color, 3, cv2.LINE_AA)

    for name in points:
        if name == "nose" or vis.get(name, 0.0) < 0.3:
            continue
        arm_joint = name.startswith(dominant) and name.split("_", 1)[1] in ARM_JOINTS
        radius = 9 if arm_joint else 6
        fill = _visibility_color(vis.get(name, 0.0)) if arm_joint else CREAM_BGR
        cv2.circle(image, px(name), radius + 3, INK_BGR, -1, cv2.LINE_AA)
        cv2.circle(image, px(name), radius, fill, -1, cv2.LINE_AA)

    # Pasek stanu: gracz, faza zamachu i postęp utrzymania pozycji.
    phase_colors = {
        "przygotowanie": DOMINANT_COLOR,
        "uzbrojony": (92, 222, 110),
        "zamach": (92, 222, 110),
        "odbicie": (92, 222, 110),
        "odrzucony": (88, 129, 239),
        "ramie": (60, 170, 250),
    }
    accent = phase_colors.get(sample.phase, color)
    label = f"G{player + 1}  {sample.phase_label}"
    scale = 0.95
    while scale > 0.5 and cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)[0][0] > banner_w - 30:
        scale -= 0.05
    cv2.rectangle(image, (bx, 6), (bx + banner_w, 56), INK_BGR, -1)
    cv2.rectangle(image, (bx, 6), (bx + 12, 56), color, -1)
    cv2.putText(image, label, (bx + 22, 42), cv2.FONT_HERSHEY_SIMPLEX, scale, accent, 2, cv2.LINE_AA)
    if sample.phase == "przygotowanie":
        filled = int((banner_w - 16) * max(0.0, min(1.0, sample.hold_progress)))
        cv2.rectangle(image, (bx + 8, 60), (bx + banner_w - 8, 72), INK_BGR, -1)
        cv2.rectangle(image, (bx + 8, 60), (bx + 8 + filled, 72), DOMINANT_COLOR, -1)


class _PoseWorker(threading.Thread):
    """Jeden wątek na kamerę; zapisuje tylko najnowszy obraz i próbkę pozy."""

    def __init__(self, camera_id: int, players: tuple[int, ...], mirror: bool, hands: list[str],
                 shared: bool, rotate_180: bool = False):
        super().__init__(name=f"AI-Tennis-camera-{camera_id}", daemon=True)
        self.camera_id = camera_id
        self.players = players
        self.mirror = mirror
        self.hands = list(hands)
        self.shared = shared
        self.rotate_180 = rotate_180
        self.stop_event = threading.Event()
        self._lock = threading.Lock()
        self._snapshot = CameraSnapshot(camera_id, players=players)
        self._filters: dict[int, dict[str, tuple[_OneEuro, _OneEuro]]] = {p: {} for p in players}
        self._detectors = {p: SwingDetector(self.hands[p] if p < len(self.hands) else "prawa") for p in players}
        self._swing_ids = {p: 0 for p in players}
        self._last_event: dict[int, tuple[str, float, float, float, float]] = {
            p: ("", 0.0, 0.0, 0.0, 1.0) for p in players
        }
        self._frame_times: list[float] = []
        self._frame_id = 0

    def latest(self) -> CameraSnapshot:
        with self._lock:
            return self._snapshot

    def stop(self) -> None:
        self.stop_event.set()

    def set_hands(self, hands: list[str]) -> None:
        self.hands = list(hands)
        for player, detector in self._detectors.items():
            detector.set_hand(self.hands[player] if player < len(self.hands) else "prawa")

    def _publish(self, **changes: Any) -> None:
        with self._lock:
            old = self._snapshot
            data = {
                "camera_id": self.camera_id,
                "status": old.status,
                "error": old.error,
                "image": old.image,
                "samples": old.samples,
                "timestamp": old.timestamp,
                "fps": old.fps,
                "players": self.players,
                "frame_id": old.frame_id,
            }
            data.update(changes)
            self._snapshot = CameraSnapshot(**data)

    # Metody otwierające źródła są osobno, żeby testy mogły podać sztuczny obraz.
    def _open_capture(self, cv2):
        capture = cv2.VideoCapture(self.camera_id, cv2.CAP_DSHOW)
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        if not capture.isOpened():
            capture.release()
            capture = cv2.VideoCapture(self.camera_id)
        return capture

    def _create_estimator(self, mp):
        # model_complexity=1 to model dostarczany w kole MediaPipe; model 0
        # wymagałby pobrania pliku z internetu przy pierwszym uruchomieniu.
        return mp.solutions.pose.Pose(
            static_image_mode=False,
            model_complexity=1,
            smooth_landmarks=False,
            enable_segmentation=False,
            min_detection_confidence=0.55,
            min_tracking_confidence=0.55,
        )

    def run(self) -> None:
        capture = None
        estimators: list[Any] = []
        try:
            import cv2
            import mediapipe as mp

            capture = self._open_capture(cv2)
            if not capture.isOpened():
                self._publish(status="niedostępna", error=f"Nie można otworzyć kamery {self.camera_id}.")
                return
            estimators = [self._create_estimator(mp) for _ in self.players]
            self._publish(status="działa", error="")

            while not self.stop_event.is_set():
                ok, frame = capture.read()
                if not ok or frame is None:
                    self._publish(status="błąd odczytu", error="Kamera przestała wysyłać obraz.")
                    time.sleep(0.12)
                    continue
                if frame.shape[1] > 640:
                    frame = cv2.resize(frame, (640, int(frame.shape[0] * 640 / frame.shape[1])))
                if self.rotate_180:
                    frame = cv2.rotate(frame, cv2.ROTATE_180)
                now = time.monotonic()
                self._process_frame(cv2, frame, estimators, now)
        except ImportError as exc:
            self._publish(status="brak biblioteki", error=f"Brak OpenCV lub MediaPipe: {exc}")
        except Exception as exc:
            traceback.print_exc()
            self._publish(status="błąd kamery", error=f"Śledzenie kamery: {exc}")
        finally:
            if capture is not None:
                capture.release()
            for estimator in estimators:
                try:
                    estimator.close()
                except Exception:
                    pass
            if self.latest().status == "działa":
                self._publish(status="zatrzymana", error="")

    def _process_frame(self, cv2, frame, estimators, now: float) -> None:
        height, width = frame.shape[:2]
        aspect = width / max(1, height)
        samples: dict[int, PoseSample] = {}
        split = self.shared and len(self.players) == 2
        for slot, player in enumerate(self.players):
            # Zakres w obrazie ekranowym (lustrzanym, jeśli włączono lustro):
            # gracz 1 zawsze po lewej stronie podglądu, gracz 2 po prawej.
            display_region = ((0.0, 0.5) if slot == 0 else (0.5, 1.0)) if split else (0.0, 1.0)
            if self.mirror:
                analysis_region = (1.0 - display_region[1], 1.0 - display_region[0])
            else:
                analysis_region = display_region
            left = int(round(analysis_region[0] * width))
            right = int(round(analysis_region[1] * width))
            crop = frame[:, left:right]
            rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
            rgb.flags.writeable = False
            result = estimators[slot].process(rgb)
            detector = self._detectors[player]
            if not result.pose_landmarks:
                detector.lost()
                self._filters[player].clear()
                continue
            sample = self._build_sample(player, result.pose_landmarks.landmark, left, right, width, now, aspect)
            if sample is not None:
                samples[player] = sample

        self._frame_id += 1
        self._frame_times = [t for t in self._frame_times if now - t < 1.0] + [now]
        preview = cv2.flip(frame, 1) if self.mirror else frame.copy()
        for slot, player in enumerate(self.players):
            region = ((0.0, 0.5) if slot == 0 else (0.5, 1.0)) if split else (0.0, 1.0)
            hand = self.hands[player] if player < len(self.hands) else "prawa"
            draw_pose_overlay(cv2, preview, samples.get(player), player, hand, region)
        if split:
            for y in range(0, height, 18):
                cv2.line(preview, (width // 2, y), (width // 2, min(height, y + 9)), CREAM_BGR, 2)
        self._publish(
            status="działa", error="", image=preview, samples=samples, timestamp=now,
            fps=float(len(self._frame_times)), frame_id=self._frame_id,
        )

    def _build_sample(self, player: int, raw, left: int, right: int, width: int, now: float,
                      aspect: float) -> PoseSample | None:
        body_visibility = [raw[i].visibility for i in (11, 12, 23, 24)]
        confidence = sum(body_visibility) / len(body_visibility)
        detector = self._detectors[player]
        if confidence < 0.3:
            detector.lost()
            return None
        crop_width = right - left
        landmarks: dict[str, tuple[float, float]] = {}
        visibility: dict[str, float] = {}
        for name, index in LANDMARK_NAMES.items():
            point = raw[index]
            x = (left + point.x * crop_width) / width
            if self.mirror:
                x = 1.0 - x
            y = point.y
            if name.endswith(("shoulder", "hip", "nose")):
                default = (1.0, 0.8)
            else:
                default = (1.4, 2.5)
            filters = self._filters[player].get(name)
            if filters is None:
                filters = (_OneEuro(*default), _OneEuro(*default))
                self._filters[player][name] = filters
            landmarks[name] = (filters[0].apply(x, now), filters[1].apply(y, now))
            visibility[name] = float(point.visibility)

        ls, rs = landmarks["left_shoulder"], landmarks["right_shoulder"]
        lh, rh = landmarks["left_hip"], landmarks["right_hip"]
        center_x = (ls[0] + rs[0] + lh[0] + rh[0]) / 4.0
        center_y = (ls[1] + rs[1] + lh[1] + rh[1]) / 4.0
        torso = max(0.12, abs((lh[1] + rh[1]) / 2 - (ls[1] + rs[1]) / 2))

        state = detector.update(now, landmarks, visibility, aspect)
        if state.event is not None:
            self._swing_ids[player] += 1
            event = state.event
            self._last_event[player] = (event.kind, event.speed, event.direction, event.confidence, event.reach)
        swing_type, swing_speed, swing_dir, swing_conf, swing_reach = self._last_event[player]
        return PoseSample(
            player=player, timestamp=now, center_x=center_x, center_y=center_y,
            torso_height=torso, confidence=confidence, landmarks=landmarks, visibility=visibility,
            phase=state.phase, phase_label=state.label, prepared=state.prepared,
            hold_progress=state.hold_progress, arm_visibility=state.arm_visibility,
            reject_reason=state.reject_reason, swing_id=self._swing_ids[player],
            swing_type=swing_type, swing_speed=swing_speed, swing_direction=swing_dir,
            swing_confidence=swing_conf, swing_reach=swing_reach,
        )


class CameraHub:
    """Zarządza maksymalnie dwiema kamerami i przypisaniem osób do graczy."""

    worker_class = _PoseWorker

    def __init__(self) -> None:
        self.workers: list[_PoseWorker] = []
        self.player_worker: dict[int, _PoseWorker] = {}
        self.detected_cameras: list[int] = []
        self.camera_names: dict[int, str] = {}
        self.scan_status = "Kliknij „Odśwież listę kamer”, aby wyszukać urządzenia."
        self.layout = "off"
        self._scan_thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return bool(self.workers)

    def start(self, camera_1: int, camera_2: int, shared: bool, mirror: bool, hands: list[str],
              local_multiplayer: bool = False, rotate_180: bool = False) -> None:
        self.stop()
        make = self.worker_class
        if not local_multiplayer:
            worker = make(camera_1, (0,), mirror, hands, shared=False, rotate_180=rotate_180)
            self.workers = [worker]
            self.player_worker = {0: worker}
            self.layout = "single"
        elif shared or camera_1 == camera_2:
            # Jedna kamera dla obu osób: lewa połowa podglądu to gracz 1.
            worker = make(camera_1, (0, 1), mirror, hands, shared=True, rotate_180=rotate_180)
            self.workers = [worker]
            self.player_worker = {0: worker, 1: worker}
            self.layout = "shared"
        else:
            first = make(camera_1, (0,), mirror, hands, shared=False, rotate_180=rotate_180)
            second = make(camera_2, (1,), mirror, hands, shared=False, rotate_180=rotate_180)
            self.workers = [first, second]
            self.player_worker = {0: first, 1: second}
            self.layout = "dual"
        for worker in self.workers:
            worker.start()

    def stop(self) -> None:
        workers, self.workers = self.workers, []
        self.player_worker = {}
        self.layout = "off"
        for worker in workers:
            worker.stop()
        for worker in workers:
            if worker.is_alive():
                worker.join(timeout=1.5)

    def set_hands(self, hands: list[str]) -> None:
        for worker in self.workers:
            worker.set_hands(hands)

    def latest_for_player(self, player: int) -> PoseSample | None:
        worker = self.player_worker.get(player)
        if worker is None:
            return None
        return worker.latest().samples.get(player)

    def snapshot_for_player(self, player: int) -> CameraSnapshot | None:
        """Obraz kamery przypisanej do gracza (w trybie dwóch kamer — osobny)."""
        worker = self.player_worker.get(player)
        return worker.latest() if worker is not None else None

    def camera_snapshots(self) -> list[CameraSnapshot]:
        return [worker.latest() for worker in self.workers]

    def camera_status(self, player: int) -> str:
        worker = self.player_worker.get(player)
        if worker is None:
            return "kamera wyłączona"
        snap = worker.latest()
        sample = snap.samples.get(player)
        if sample is not None and time.monotonic() - sample.timestamp < 0.8:
            return "śledzenie działa"
        if snap.error:
            return snap.error
        if snap.status == "oczekiwanie":
            return "uruchamianie kamery"
        if snap.status == "działa":
            return "kamera działa, nie widzi sylwetki"
        return snap.status

    def refresh_cameras(self) -> None:
        if self._scan_thread is not None and self._scan_thread.is_alive():
            return
        self.scan_status = "Wyszukiwanie kamer 0–7…"

        def scan() -> None:
            try:
                import cv2
                from .camera_devices import enumerate_directshow_camera_names

                device_names = enumerate_directshow_camera_names()
                found = []
                for index in range(8):
                    capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
                    if capture.isOpened():
                        ok, _ = capture.read()
                        if ok:
                            found.append(index)
                    capture.release()
                self.detected_cameras = found
                self.camera_names = {
                    index: device_names[index] if index < len(device_names) else f"Kamera {index}"
                    for index in found
                }
                self.scan_status = "Kamery: " + (", ".join(str(x) for x in found) if found else "nie wykryto")
            except Exception as exc:
                self.scan_status = f"Nie można sprawdzić kamer: {exc}"

        self._scan_thread = threading.Thread(target=scan, name="AI-Tennis-camera-scan", daemon=True)
        self._scan_thread.start()


__all__ = ["CameraHub", "CameraSnapshot", "PoseSample", "STROKE_LABELS", "draw_pose_overlay"]
