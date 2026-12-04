"""Automatyczny przegląd ekranów gry na sztucznych kamerach.

Uruchomienie (z katalogu projektu):

    .venv\\Scripts\\python.exe tools\\visual_check.py output\\visual-check

Skrypt nie otwiera prawdziwej kamery. Każda „kamera” to rysowana sylwetka,
której punkty przechodzą przez ten sam kod co obraz z MediaPipe: filtr,
detektor zamachów i rysowanie szkieletu. Zrzuty ekranu nie zawierają więc
obrazu z kamery ani danych ciała prawdziwej osoby.
"""

from __future__ import annotations

import math
import os
import sys
import time
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import cv2  # noqa: E402  (MediaPipe/OpenCV przed Panda3D, jak w main.py)
import numpy as np  # noqa: E402

import main as game  # noqa: E402
from panda3d.core import Filename  # noqa: E402
from tests.synthetic_pose import (  # noqa: E402
    BH_FINISH_ELBOW, BH_FINISH_WRIST, BH_LOAD_ELBOW, BH_LOAD_WRIST,
    FH_FINISH_ELBOW, FH_FINISH_WRIST, FH_LOAD_ELBOW, FH_LOAD_WRIST,
    READY_ELBOW, READY_WRIST, SERVE_FINISH_ELBOW, SERVE_FINISH_WRIST,
    SERVE_LOAD_ELBOW, SERVE_LOAD_WRIST, body_points, ease, lerp,
)
from vision import tracker  # noqa: E402

INDEX = {name: index for name, index in tracker.LANDMARK_NAMES.items()}
BACKGROUNDS = {0: (70, 92, 58), 1: (64, 58, 104), 2: (90, 70, 40)}


def scripted_pose(t: float, routine: str):
    """Pozycja nadgarstka i łokcia w danej chwili wybranej sekwencji."""
    cycle = 2.6
    phase = t % cycle
    if routine == "idle":
        return READY_WRIST, READY_ELBOW
    load_w, load_e, fin_w, fin_e = {
        "forehand": (FH_LOAD_WRIST, FH_LOAD_ELBOW, FH_FINISH_WRIST, FH_FINISH_ELBOW),
        "backhand": (BH_LOAD_WRIST, BH_LOAD_ELBOW, BH_FINISH_WRIST, BH_FINISH_ELBOW),
        "serwis": (SERVE_LOAD_WRIST, SERVE_LOAD_ELBOW, SERVE_FINISH_WRIST, SERVE_FINISH_ELBOW),
    }[routine]
    if phase < 0.6:
        k = ease(phase / 0.6)
        return lerp(READY_WRIST, load_w, k), lerp(READY_ELBOW, load_e, k)
    if phase < 1.2:
        return load_w, load_e
    if phase < 1.45:
        k = ease((phase - 1.2) / 0.25)
        return lerp(load_w, fin_w, k), lerp(load_e, fin_e, k)
    if phase < 2.0:
        k = ease((phase - 1.45) / 0.55)
        return lerp(fin_w, READY_WRIST, k), lerp(fin_e, READY_ELBOW, k)
    return READY_WRIST, READY_ELBOW


class FakeWorker(tracker._PoseWorker):
    """Wątek kamery bez kamery: rysowana sylwetka i punkty jak z MediaPipe."""

    routines = {0: "forehand", 1: "backhand"}
    lean = {0: 0.0, 1: 0.0}

    def run(self) -> None:
        self._publish(status="działa", error="")
        start = time.monotonic()
        while not self.stop_event.is_set():
            now = time.monotonic()
            frame = np.zeros((480, 640, 3), np.uint8)
            frame[:] = BACKGROUNDS.get(self.camera_id, (60, 60, 60))
            cv2.rectangle(frame, (0, 360), (640, 480), tuple(int(c * 0.7) for c in frame[0, 0]), -1)
            cv2.putText(frame, f"SZTUCZNA KAMERA {self.camera_id}", (180, 455), cv2.FONT_HERSHEY_SIMPLEX,
                        0.8, (230, 230, 230), 2, cv2.LINE_AA)
            samples = {}
            split = self.shared and len(self.players) == 2
            raw_by_player = {}
            for slot, player in enumerate(self.players):
                hand = self.hands[player] if player < len(self.hands) else "prawa"
                wrist, elbow = scripted_pose(now - start + player * 0.7, self.routines.get(player, "idle"))
                center_x = (0.25 if slot == 0 else 0.75) if split else 0.5
                points, vis = body_points(wrist, elbow, hand=hand, center=(center_x * 4 / 3, 0.36),
                                          lean=self.lean.get(player, 0.0) * math.sin(now - start))
                raw_by_player[player] = (points, vis)
                self._draw_mannequin(frame, points)
            # Rysunek powstaje w układzie ekranu; do analizy odwracamy go jak kamerę.
            analysis = cv2.flip(frame, 1) if self.mirror else frame
            width = analysis.shape[1]
            for slot, player in enumerate(self.players):
                points, vis = raw_by_player[player]
                display_region = ((0.0, 0.5) if slot == 0 else (0.5, 1.0)) if split else (0.0, 1.0)
                region = (1.0 - display_region[1], 1.0 - display_region[0]) if self.mirror else display_region
                left, right = int(region[0] * width), int(region[1] * width)
                raw = [SimpleNamespace(x=0.5, y=0.5, visibility=0.0) for _ in range(33)]
                for name, (x, y) in points.items():
                    ax = 1.0 - x if self.mirror else x
                    raw[INDEX[name]] = SimpleNamespace(x=(ax * width - left) / max(1, right - left), y=y,
                                                       visibility=vis[name])
                for name in ("left_knee", "right_knee", "left_ankle", "right_ankle"):
                    side = name.split("_")[0]
                    hip = points[f"{side}_hip"]
                    dy = 0.17 if "knee" in name else 0.33
                    ax = 1.0 - hip[0] if self.mirror else hip[0]
                    raw[INDEX[name]] = SimpleNamespace(x=(ax * width - left) / max(1, right - left),
                                                       y=hip[1] + dy, visibility=0.9)
                sample = self._build_sample(player, raw, left, right, width, now, 4 / 3)
                if sample is not None:
                    samples[player] = sample
            self._frame_id += 1
            self._frame_times = [t for t in self._frame_times if now - t < 1.0] + [now]
            preview = frame.copy()
            for slot, player in enumerate(self.players):
                region = ((0.0, 0.5) if slot == 0 else (0.5, 1.0)) if split else (0.0, 1.0)
                hand = self.hands[player] if player < len(self.hands) else "prawa"
                tracker.draw_pose_overlay(cv2, preview, samples.get(player), player, hand, region)
            self._publish(status="działa", error="", image=preview, samples=samples, timestamp=now,
                          fps=float(len(self._frame_times)), frame_id=self._frame_id)
            time.sleep(1 / 30)

    @staticmethod
    def _draw_mannequin(frame, points):
        h, w = frame.shape[:2]

        def p(name):
            x, y = points[name]
            return int(x * w), int(y * h)

        body = (205, 196, 180)
        for a, b in (("left_shoulder", "right_shoulder"), ("left_shoulder", "left_hip"),
                     ("right_shoulder", "right_hip"), ("left_hip", "right_hip"),
                     ("left_shoulder", "left_elbow"), ("left_elbow", "left_wrist"),
                     ("right_shoulder", "right_elbow"), ("right_elbow", "right_wrist")):
            cv2.line(frame, p(a), p(b), body, 22, cv2.LINE_AA)
        cv2.circle(frame, p("nose"), 34, body, -1, cv2.LINE_AA)


def main(out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    game.CameraHub.refresh_cameras = lambda self: setattr(self, "scan_status", "Kamery: 0, 1 (sztuczne)")
    game.CameraHub.worker_class = FakeWorker
    app = game.AITennisApp()
    app.camera_startup_checked = True
    app.camera_hub.detected_cameras = [0, 1]
    app.camera_hub.camera_names = {0: "Sztuczna kamera A", 1: "Sztuczna kamera B"}
    app.settings["camera_1"], app.settings["camera_2"] = 0, 1
    app.settings["shared_camera"] = False
    app.settings["calibration"] = [{}, {}]
    app._save = lambda: None  # nie nadpisuj ustawień użytkownika

    def frames(n):
        for _ in range(n):
            app.taskMgr.step()
            time.sleep(1 / 120)

    def shot(name):
        frames(4)
        path = os.path.join(out_dir, name + ".png")
        app.win.saveScreenshot(Filename.fromOsSpecific(path))
        print("zrzut", path)

    def set_mode(mode):
        app.settings["mode"] = mode
        app._sync_menu()

    frames(20)
    shot("01_menu")

    set_mode("ai")
    app._open_camera_setup()
    app._restart_cameras()
    frames(60)
    shot("02_camera_single")

    # Kalibracja gracza 1: gotowość, forehand, backhand, serwis ze sztucznej kamery.
    FakeWorker.routines = {0: "idle"}
    app._begin_calibration(0)
    for step, routine in ((0, "idle"), (1, "forehand"), (2, "backhand"), (3, "serwis")):
        FakeWorker.routines = {0: routine}
        deadline = time.monotonic() + 12
        while app.calibration_player is not None and app.calibration_step == step and time.monotonic() < deadline:
            frames(4)
            if step == 2 and app.calibration_step == 2 and not os.path.exists(os.path.join(out_dir, "02b_calibration.png")):
                shot("02b_calibration")
    print("kalibracja zakończona:", app.calibration_finished,
          app.settings["calibration"][0].get("swing_speed"))
    shot("02c_calibration_done")
    app._cancel_calibration()
    FakeWorker.routines = {0: "forehand", 1: "backhand"}

    set_mode("local")
    app._restart_cameras()
    frames(70)
    snaps = app.camera_hub.camera_snapshots()
    distinct = len(snaps) == 2 and snaps[0].camera_id != snaps[1].camera_id and \
        snaps[0].image is not None and snaps[1].image is not None and \
        float(np.abs(snaps[0].image.astype(int) - snaps[1].image.astype(int)).mean()) > 5
    print("dwie kamery, osobne obrazy:", distinct, [s.camera_id for s in snaps])
    shot("03_camera_dual")

    app.settings["shared_camera"] = True
    app._restart_cameras()
    frames(60)
    shot("04_camera_shared")
    app.settings["shared_camera"] = False

    # Mecz z AI: serwis, wymiana.
    set_mode("ai")
    app._restart_cameras()
    app._close_camera_setup()
    app._start_game()
    frames(40)
    shot("05_match_serve")
    app.match.phase_timer = 0
    app.last_swing_events[0] = {"type": "manual", "speed": 3.2, "direction": 0.2, "time": 0}
    frames(70)
    shot("06_match_rally")
    frames(60)
    shot("07_match_rally_later")

    app._toggle_menu()
    frames(5)
    shot("08_pause")
    app._go_home()

    # Trening.
    set_mode("training")
    app._restart_cameras()
    app._start_game()
    frames(130)
    shot("09_training")
    app._go_home()

    # Samouczek: kroki zaliczane przez sztuczną kamerę.
    set_mode("tutorial")
    FakeWorker.routines = {0: "idle"}
    FakeWorker.lean = {0: 0.0}
    app._restart_cameras()
    app._start_game()
    frames(30)
    shot("10_tutorial_step1")
    deadline = time.monotonic() + 8
    while app.tutorial_step == 0 and time.monotonic() < deadline:
        frames(5)
    print("samouczek krok po ustawieniu:", app.tutorial_step + 1)
    FakeWorker.lean = {0: 1.2}
    deadline = time.monotonic() + 10
    while app.tutorial_step == 1 and time.monotonic() < deadline:
        frames(5)
    print("samouczek krok po ruchu:", app.tutorial_step + 1)
    FakeWorker.lean = {0: 0.0}
    for step, routine in ((2, "forehand"), (3, "forehand"), (4, "backhand"), (5, "serwis")):
        FakeWorker.routines = {0: routine}
        deadline = time.monotonic() + 14
        captured = False
        while app.tutorial_active and app.tutorial_step == step and time.monotonic() < deadline:
            frames(4)
            if step == 3 and not captured and app.tutorial_reps == 1:
                shot("11_tutorial_forehand")
                captured = True
        print(f"samouczek: krok {step + 1} ({routine}) zaliczony:", app.tutorial_step > step or app.tutorial_complete)
    frames(20)
    shot("12_tutorial_done")
    app._go_home()

    # Dwóch graczy, dwie osobne kamery.
    FakeWorker.routines = {0: "forehand", 1: "backhand"}
    set_mode("local")
    app._restart_cameras()
    app._start_game()
    frames(60)
    shot("13_local_two_cameras")
    app.match.phase_timer = 0
    app.last_swing_events[0] = {"type": "manual", "speed": 3.2, "direction": 0.0, "time": 0}
    frames(60)
    shot("14_local_rally")

    # Wynik meczu.
    for _ in range(48):
        app.match.grant_demo_point(0)
        app.match.phase = "serve" if app.match.phase == "point_pause" else app.match.phase
    frames(10)
    shot("15_results")
    app.camera_hub.stop()
    app.userExit()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "output", "visual-check"))
