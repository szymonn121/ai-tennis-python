"""Wątkowe śledzenie pozy MediaPipe z buforem najnowszej klatki."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
import threading
import time
import traceback
from typing import Any


@dataclass
class PoseSample:
    player: int
    timestamp: float
    center_x: float
    center_y: float
    torso_height: float
    confidence: float
    landmarks: dict[str, tuple[float, float]] = field(default_factory=dict)
    phase: str = "brak sylwetki"
    swing_id: int = 0
    swing_type: str = ""
    swing_speed: float = 0.0
    swing_direction: float = 0.0


@dataclass
class CameraSnapshot:
    camera_id: int
    status: str = "oczekiwanie"
    error: str = ""
    image: Any = None
    samples: dict[int, PoseSample] = field(default_factory=dict)
    timestamp: float = 0.0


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
    """Filtr One Euro: mocniej wygładza bezruch, szybciej podąża za zamachem."""

    def __init__(self, min_cutoff: float = 1.6, beta: float = 0.18, derivative_cutoff: float = 1.0):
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
        dt = 0.001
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


class _PoseWorker(threading.Thread):
    """Jeden wątek na kamerę; zapisuje tylko najnowszy obraz i próbkę pozy."""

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
    }
    SKELETON_CONNECTIONS = (
        ("left_shoulder", "right_shoulder"),
        ("left_shoulder", "left_elbow"),
        ("left_elbow", "left_wrist"),
        ("right_shoulder", "right_elbow"),
        ("right_elbow", "right_wrist"),
        ("left_shoulder", "left_hip"),
        ("right_shoulder", "right_hip"),
        ("left_hip", "right_hip"),
    )
    PLAYER_COLORS = ((72, 238, 191), (80, 145, 255))

    def __init__(self, camera_id: int, players: tuple[int, ...], mirror: bool, hands: list[str], shared: bool, rotate_180: bool = True):
        super().__init__(name=f"AI-Tennis-camera-{camera_id}", daemon=True)
        self.camera_id = camera_id
        self.players = players
        self.mirror = mirror
        self.hands = hands
        self.shared = shared
        self.rotate_180 = rotate_180
        self.stop_event = threading.Event()
        self._lock = threading.Lock()
        self._snapshot = CameraSnapshot(camera_id)
        self._histories: dict[int, deque[tuple[float, float, float]]] = {p: deque(maxlen=10) for p in players}
        self._filters: dict[int, dict[str, tuple[_OneEuro, _OneEuro]]] = {p: {} for p in players}
        self._swing_ids = {p: 0 for p in players}
        self._last_swing = {p: 0.0 for p in players}
        self._gesture_states = {
            p: {
                "candidate_since": None,
                "candidate_x": 0.0,
                "candidate_y": 0.0,
                "candidate_overhead": False,
                "armed": False,
                "loaded_at": 0.0,
                "start_x": 0.0,
                "start_y": 0.0,
                "overhead": False,
            }
            for p in players
        }
        self._last_event: dict[int, tuple[str, float, float]] = {p: ("", 0.0, 0.0) for p in players}

    def latest(self) -> CameraSnapshot:
        with self._lock:
            return self._snapshot

    def stop(self) -> None:
        self.stop_event.set()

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
            }
            data.update(changes)
            self._snapshot = CameraSnapshot(**data)

    def run(self) -> None:
        capture = None
        estimators: list[Any] = []
        hand_estimators: list[Any] = []
        try:
            import cv2
            import mediapipe as mp

            capture = cv2.VideoCapture(self.camera_id, cv2.CAP_DSHOW)
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            if not capture.isOpened():
                capture.release()
                capture = cv2.VideoCapture(self.camera_id)
            if not capture.isOpened():
                self._publish(status="niedostępna", error="Nie można otworzyć kamery.")
                return
            for _ in self.players:
                estimators.append(mp.solutions.pose.Pose(
                    static_image_mode=False,
                    model_complexity=0,
                    smooth_landmarks=False,
                    enable_segmentation=False,
                    min_detection_confidence=0.5,
                    min_tracking_confidence=0.5,
                ))
            # Jeden model dłoni na kamerę służy obu osobom, jeśli używają wspólnego kadru.
            hand_estimators.append(mp.solutions.hands.Hands(
                static_image_mode=False,
                max_num_hands=2,
                model_complexity=0,
                min_detection_confidence=0.48,
                min_tracking_confidence=0.48,
            ))
            self._publish(status="działa", error="")

            while not self.stop_event.is_set():
                ok, frame = capture.read()
                if not ok:
                    self._publish(status="błąd odczytu", error="Kamera przestała wysyłać obraz.")
                    time.sleep(0.12)
                    continue
                if self.rotate_180:
                    frame = cv2.rotate(frame, cv2.ROTATE_180)
                if self.mirror:
                    frame = cv2.flip(frame, 1)
                height, width = frame.shape[:2]
                now = time.monotonic()
                samples: dict[int, PoseSample] = {}
                preview = frame.copy()
                full_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                full_rgb.flags.writeable = False
                hand_result = hand_estimators[0].process(full_rgb)
                all_hand_wrists = []
                if hand_result.multi_hand_landmarks:
                    for hand_landmarks in hand_result.multi_hand_landmarks:
                        wrist = hand_landmarks.landmark[0]
                        all_hand_wrists.append((wrist.x, wrist.y))
                for slot, player in enumerate(self.players):
                    if self.shared and len(self.players) == 2:
                        # Stabilne przypisanie: lewa połowa kadru to gracz 1, prawa to gracz 2.
                        left = 0 if slot == 0 else width // 2
                        right = width // 2 if slot == 0 else width
                        crop = frame[:, left:right]
                    else:
                        left, right = 0, width
                        crop = frame
                    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
                    rgb.flags.writeable = False
                    result = estimators[slot].process(rgb)
                    hand_wrists = [(x, y) for x, y in all_hand_wrists if left / width <= x <= right / width]
                    if not result.pose_landmarks:
                        self._histories[player].clear()
                        self._gesture_states[player]["candidate_since"] = None
                        self._gesture_states[player]["armed"] = False
                        continue
                    raw = result.pose_landmarks.landmark
                    visible = [raw[i].visibility for i in (11, 12, 15, 16, 23, 24)]
                    confidence = sum(visible) / len(visible)
                    if confidence < 0.25:
                        self._histories[player].clear()
                        self._gesture_states[player]["candidate_since"] = None
                        self._gesture_states[player]["armed"] = False
                        continue
                    crop_width = right - left
                    landmarks: dict[str, tuple[float, float]] = {}
                    landmark_visibility: dict[str, float] = {}
                    for name, index in self.LANDMARK_NAMES.items():
                        point = raw[index]
                        px = (left + point.x * crop_width) / width
                        py = point.y
                        if name in ("left_wrist", "right_wrist") and hand_wrists:
                            candidate = min(hand_wrists, key=lambda wrist: math.hypot(wrist[0] - px, wrist[1] - py))
                            if math.hypot(candidate[0] - px, candidate[1] - py) < 0.10:
                                px = candidate[0] * 0.35 + px * 0.65
                                py = candidate[1] * 0.35 + py * 0.65
                        filters = self._filters[player].get(name)
                        if filters is None:
                            filters = (_OneEuro(), _OneEuro())
                            self._filters[player][name] = filters
                        px = filters[0].apply(px, now)
                        py = filters[1].apply(py, now)
                        landmarks[name] = (px, py)
                        landmark_visibility[name] = point.visibility
                    ls, rs = landmarks["left_shoulder"], landmarks["right_shoulder"]
                    lh, rh = landmarks["left_hip"], landmarks["right_hip"]
                    center_x = (ls[0] + rs[0] + lh[0] + rh[0]) / 4.0
                    center_y = (ls[1] + rs[1] + lh[1] + rh[1]) / 4.0
                    torso = max(0.12, abs((lh[1] + rh[1]) / 2 - (ls[1] + rs[1]) / 2))
                    dominant = "right" if self.hands[player] == "prawa" else "left"
                    arm_confidence = min(
                        landmark_visibility[f"{dominant}_{joint}"]
                        for joint in ("shoulder", "elbow", "wrist")
                    )
                    swing_type, swing_speed, swing_dir, phase = self._gesture(
                        player, landmarks, torso, now, arm_confidence
                    )
                    if swing_type:
                        self._last_event[player] = (swing_type, swing_speed, swing_dir)
                    else:
                        # Zdarzenie zostaje w najnowszej próbce; renderer może je odebrać bez klatki-kolejki.
                        swing_type, swing_speed, swing_dir = self._last_event[player]
                    sample = PoseSample(
                        player=player, timestamp=now, center_x=center_x, center_y=center_y,
                        torso_height=torso, confidence=confidence, landmarks=landmarks,
                        phase=phase, swing_id=self._swing_ids[player], swing_type=swing_type,
                        swing_speed=swing_speed, swing_direction=swing_dir,
                    )
                    samples[player] = sample
                    color = self.PLAYER_COLORS[player % len(self.PLAYER_COLORS)]
                    for start, end in self.SKELETON_CONNECTIONS:
                        if landmark_visibility[start] < 0.30 or landmark_visibility[end] < 0.30:
                            continue
                        start_px = tuple(int(value * scale) for value, scale in zip(landmarks[start], (width, height)))
                        end_px = tuple(int(value * scale) for value, scale in zip(landmarks[end], (width, height)))
                        cv2.line(preview, start_px, end_px, color, 3, cv2.LINE_AA)
                    for name, point in landmarks.items():
                        if landmark_visibility[name] < 0.25:
                            continue
                        radius = 5 if name.endswith("wrist") else 4
                        cv2.circle(
                            preview, (int(point[0] * width), int(point[1] * height)),
                            radius, (245, 250, 232), -1, cv2.LINE_AA,
                        )
                        cv2.circle(
                            preview, (int(point[0] * width), int(point[1] * height)),
                            radius + 1, color, 2, cv2.LINE_AA,
                        )
                    label = f"GRACZ {player + 1}  |  {phase}"
                    label_x = 8 if player % 2 == 0 else max(8, width - 250)
                    label_y = 25
                    cv2.rectangle(preview, (label_x - 4, label_y - 19), (label_x + 238, label_y + 5), (10, 48, 52), -1)
                    cv2.putText(
                        preview, label, (label_x, label_y), cv2.FONT_HERSHEY_SIMPLEX,
                        0.46, color, 1, cv2.LINE_AA,
                    )
                    for wrist in hand_wrists:
                        cv2.circle(preview, (int(wrist[0] * width), int(wrist[1] * height)), 5, (60, 170, 255), 1)
                self._publish(status="działa", error="", image=preview, samples=samples, timestamp=now)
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
            for estimator in hand_estimators:
                try:
                    estimator.close()
                except Exception:
                    pass
            if self.latest().status == "działa":
                self._publish(status="zatrzymana", error="")

    def _gesture(
        self,
        player: int,
        points: dict[str, tuple[float, float]],
        torso: float,
        now: float,
        arm_confidence: float = 1.0,
    ) -> tuple[str, float, float, str]:
        hand = self.hands[player] if player < len(self.hands) else "prawa"
        side = "right" if hand == "prawa" else "left"
        opposite = "left" if side == "right" else "right"
        wrist = points[f"{side}_wrist"]
        shoulder = points[f"{side}_shoulder"]
        elbow = points[f"{side}_elbow"]
        opposite_shoulder = points[f"{opposite}_shoulder"]
        scale = max(0.12, torso)
        shoulder_mid_x = (points["left_shoulder"][0] + points["right_shoulder"][0]) * 0.5
        shoulder_mid_y = (points["left_shoulder"][1] + points["right_shoulder"][1]) * 0.5
        hip_mid_x = (points["left_hip"][0] + points["right_hip"][0]) * 0.5
        torso_center_x = (shoulder_mid_x + hip_mid_x) * 0.5
        wrist_x = (wrist[0] - torso_center_x) / scale
        wrist_y = (wrist[1] - shoulder_mid_y) / scale
        reach = math.hypot(wrist[0] - shoulder[0], wrist[1] - shoulder[1]) / scale
        upper_arm = math.hypot(shoulder[0] - elbow[0], shoulder[1] - elbow[1])
        forearm = math.hypot(wrist[0] - elbow[0], wrist[1] - elbow[1])
        extension = math.hypot(wrist[0] - shoulder[0], wrist[1] - shoulder[1]) / max(0.001, upper_arm + forearm)
        state = self._gesture_states[player]
        history = self._histories[player]

        if arm_confidence < 0.48:
            history.clear()
            state["candidate_since"] = None
            state["armed"] = False
            return "", 0.0, 0.0, "POKAZ CALE RAMIE"

        # Measure the hand relative to the torso so leaning or walking cannot
        # masquerade as an arm stroke.
        history.append((now, wrist_x, wrist_y))
        speed = dx = dy = 0.0
        previous = None
        if len(history) >= 4:
            previous = history[-4]
            dt = max(0.025, now - previous[0])
            dx = wrist_x - previous[1]
            dy = wrist_y - previous[2]
            speed = math.hypot(dx, dy) / dt

        # The dominant shoulder gives a camera-independent screen direction.
        dominant_axis = 1.0 if shoulder[0] >= opposite_shoulder[0] else -1.0
        overhead = wrist_y < -0.34 and reach > 0.56
        loaded_cue = (
            (abs(wrist_x) > 0.36 and reach > 0.55 and extension > 0.46)
            or (overhead and extension > 0.46)
        )

        if loaded_cue and not state["armed"]:
            candidate_since = state["candidate_since"]
            if candidate_since is None or math.hypot(
                wrist_x - state["candidate_x"], wrist_y - state["candidate_y"]
            ) > 0.20:
                state["candidate_since"] = now
                state["candidate_x"] = wrist_x
                state["candidate_y"] = wrist_y
                state["candidate_overhead"] = overhead
            elif now - candidate_since >= 0.14:
                state["armed"] = True
                state["loaded_at"] = now
                state["start_x"] = state["candidate_x"]
                state["start_y"] = state["candidate_y"]
                state["overhead"] = state["candidate_overhead"]
        elif not state["armed"]:
            state["candidate_since"] = None

        event = ""
        if state["armed"]:
            if now - state["loaded_at"] > 1.35:
                state["armed"] = False
                state["candidate_since"] = None
            elif not state["overhead"] and abs(wrist_x) > abs(state["start_x"]) + 0.05:
                # Keep the farthest point as the backswing position.
                state["start_x"] = wrist_x
                state["start_y"] = wrist_y
            elif state["overhead"] and wrist_y < state["start_y"] - 0.04:
                state["start_x"] = wrist_x
                state["start_y"] = wrist_y

        if state["armed"]:
            lateral_travel = abs(state["start_x"] - wrist_x)
            total_travel = math.hypot(state["start_x"] - wrist_x, state["start_y"] - wrist_y)
            progress_to_body = abs(state["start_x"]) - abs(wrist_x)
            strong_extension = extension >= 0.58 and reach >= 0.62
            fast_enough = speed >= 1.85 and now - self._last_swing[player] >= 0.85
            full_stroke = (
                lateral_travel >= 0.52
                and total_travel >= 0.58
                and progress_to_body >= 0.20
                and abs(dx) >= 0.38
            )
            service_stroke = state["overhead"] and dy >= 0.36 and total_travel >= 0.48
            if fast_enough and strong_extension and service_stroke:
                event = "serwis"
            elif fast_enough and strong_extension and full_stroke:
                starts_on_dominant_side = state["start_x"] * dominant_axis > 0.0
                event = "forehand" if starts_on_dominant_side else "backhand"

        if event:
            self._last_swing[player] = now
            self._swing_ids[player] += 1
            state["candidate_since"] = None
            state["armed"] = False
            phase = "SERWIS" if event == "serwis" else "ODBIJ"
        elif state["armed"]:
            phase = "PELNY ZAMACH"
        elif state["candidate_since"] is not None:
            phase = "USTAW ZAMACH"
        elif speed > 1.0:
            phase = "BRAK PRZYGOTOWANIA"
        elif overhead:
            phase = "SERWIS NAD GLOWA"
        else:
            phase = "GOTOWOSC"

        direction = max(-1.0, min(1.0, dx / max(0.012, abs(dx) + abs(dy))))
        return event, min(5.0, speed), direction, phase


class CameraHub:
    """Zarządza maksymalnie dwiema kamerami i przypisaniem osób do graczy."""

    def __init__(self) -> None:
        self.workers: list[_PoseWorker] = []
        self.player_worker: dict[int, _PoseWorker] = {}
        self.detected_cameras: list[int] = []
        self.camera_names: dict[int, str] = {}
        self.scan_status = "Kliknij „Odśwież listę kamer”, aby wyszukać urządzenia."
        self._scan_thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return bool(self.workers)

    def start(self, camera_1: int, camera_2: int, shared: bool, mirror: bool, hands: list[str], local_multiplayer: bool = False, rotate_180: bool = True) -> None:
        self.stop()
        if not local_multiplayer:
            worker = _PoseWorker(camera_1, (0,), mirror, hands, shared=False, rotate_180=rotate_180)
            self.workers.append(worker)
            self.player_worker = {0: worker}
            worker.start()
        elif shared or camera_1 == camera_2:
            worker = _PoseWorker(camera_1, (0, 1), mirror, hands, shared=True, rotate_180=rotate_180)
            self.workers.append(worker)
            self.player_worker = {0: worker, 1: worker}
            worker.start()
        else:
            first = _PoseWorker(camera_1, (0,), mirror, hands, shared=False, rotate_180=rotate_180)
            second = _PoseWorker(camera_2, (1,), mirror, hands, shared=False, rotate_180=rotate_180)
            self.workers.extend((first, second))
            self.player_worker = {0: first, 1: second}
            first.start()
            second.start()
    def stop(self) -> None:
        workers, self.workers = self.workers, []
        self.player_worker = {}
        for worker in workers:
            worker.stop()
        for worker in workers:
            if worker.is_alive():
                worker.join(timeout=1.2)

    def latest_for_player(self, player: int) -> PoseSample | None:
        worker = self.player_worker.get(player)
        if worker is None:
            return None
        return worker.latest().samples.get(player)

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
