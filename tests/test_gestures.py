import functools
import math
import random
import sys
import unittest

from tests.synthetic_pose import (
    BH_FINISH_ELBOW, BH_FINISH_WRIST, BH_LOAD_ELBOW, BH_LOAD_WRIST,
    FH_FINISH_ELBOW, FH_FINISH_WRIST, FH_LOAD_ELBOW, FH_LOAD_WRIST,
    READY_ELBOW, READY_WRIST, SERVE_FINISH_ELBOW, SERVE_FINISH_WRIST,
    SERVE_LOAD_ELBOW, SERVE_LOAD_WRIST, Sequence,
)
from vision.gestures import SwingDetector


def forehand(seq, hold=0.35, swing=0.22, **kw):
    seq.hold(READY_WRIST, READY_ELBOW, 0.3, **kw)
    seq.move(READY_WRIST, READY_ELBOW, FH_LOAD_WRIST, FH_LOAD_ELBOW, 0.5, **kw)
    seq.hold(FH_LOAD_WRIST, FH_LOAD_ELBOW, hold, **kw)
    seq.move(FH_LOAD_WRIST, FH_LOAD_ELBOW, FH_FINISH_WRIST, FH_FINISH_ELBOW, swing, **kw)
    seq.hold(FH_FINISH_WRIST, FH_FINISH_ELBOW, 0.2, **kw)
    seq.move(FH_FINISH_WRIST, FH_FINISH_ELBOW, READY_WRIST, READY_ELBOW, 0.7, **kw)
    seq.hold(READY_WRIST, READY_ELBOW, 0.6, **kw)


class SwingDetectorTests(unittest.TestCase):
    def test_forehand_with_preparation_and_hold(self):
        seq = Sequence(SwingDetector("prawa"))
        forehand(seq)
        self.assertEqual([e.kind for e in seq.events], ["forehand"])
        event = seq.events[0]
        self.assertGreater(event.confidence, 0.6)
        self.assertGreater(event.speed, 1.2)
        self.assertIn("uzbrojony", seq.phases)

    def test_backhand(self):
        seq = Sequence(SwingDetector("prawa"))
        seq.hold(READY_WRIST, READY_ELBOW, 0.3)
        seq.move(READY_WRIST, READY_ELBOW, BH_LOAD_WRIST, BH_LOAD_ELBOW, 0.5)
        seq.hold(BH_LOAD_WRIST, BH_LOAD_ELBOW, 0.35)
        seq.move(BH_LOAD_WRIST, BH_LOAD_ELBOW, BH_FINISH_WRIST, BH_FINISH_ELBOW, 0.24)
        seq.hold(BH_FINISH_WRIST, BH_FINISH_ELBOW, 0.3)
        self.assertEqual([e.kind for e in seq.events], ["backhand"])

    def test_serve(self):
        seq = Sequence(SwingDetector("prawa"))
        seq.hold(READY_WRIST, READY_ELBOW, 0.3)
        seq.move(READY_WRIST, READY_ELBOW, SERVE_LOAD_WRIST, SERVE_LOAD_ELBOW, 0.6)
        seq.hold(SERVE_LOAD_WRIST, SERVE_LOAD_ELBOW, 0.35)
        seq.move(SERVE_LOAD_WRIST, SERVE_LOAD_ELBOW, SERVE_FINISH_WRIST, SERVE_FINISH_ELBOW, 0.28)
        seq.hold(SERVE_FINISH_WRIST, SERVE_FINISH_ELBOW, 0.3)
        self.assertEqual([e.kind for e in seq.events], ["serwis"])

    def test_left_handed_forehand(self):
        seq = Sequence(SwingDetector("lewa"), hand="lewa")
        forehand(seq)
        self.assertEqual([e.kind for e in seq.events], ["forehand"])

    def test_wrong_hand_setting_does_not_hit_with_other_arm(self):
        # Gracz praworęczny, detektor ustawiony na lewą rękę: lewa ręka stoi.
        seq = Sequence(SwingDetector("lewa"), hand="prawa")
        forehand(seq)
        self.assertEqual(seq.events, [])

    def test_repeated_forehands_with_noise(self):
        rng = random.Random(7)
        seq = Sequence(SwingDetector("prawa"), noise=0.003, rng=rng)
        for _ in range(4):
            forehand(seq)
        self.assertEqual([e.kind for e in seq.events], ["forehand"] * 4)

    def test_no_hit_without_hold(self):
        # Szybki zamach od razu z pozycji gotowości, bez przygotowania.
        seq = Sequence(SwingDetector("prawa"))
        seq.hold(READY_WRIST, READY_ELBOW, 0.4)
        seq.move(READY_WRIST, READY_ELBOW, FH_LOAD_WRIST, FH_LOAD_ELBOW, 0.12)
        seq.move(FH_LOAD_WRIST, FH_LOAD_ELBOW, FH_FINISH_WRIST, FH_FINISH_ELBOW, 0.2)
        seq.hold(FH_FINISH_WRIST, FH_FINISH_ELBOW, 0.4)
        self.assertEqual(seq.events, [])

    def test_hand_waving_from_fixed_elbow_is_ignored(self):
        seq = Sequence(SwingDetector("prawa"))
        elbow = (0.55, 0.15)
        for i in range(90):
            t = i / 30.0
            angle = math.sin(t * 2 * math.pi * 2.5) * 1.1
            wrist = (elbow[0] + math.sin(angle) * 0.45, elbow[1] - math.cos(angle) * 0.45)
            seq.frame(wrist, elbow)
        self.assertEqual(seq.events, [])

    def test_wrist_flick_with_still_elbow_is_ignored(self):
        seq = Sequence(SwingDetector("prawa"))
        seq.hold(FH_LOAD_WRIST, FH_LOAD_ELBOW, 0.4)
        # Nadgarstek przeskakuje szybko przed tułów, łokieć zostaje na miejscu.
        seq.move(FH_LOAD_WRIST, FH_LOAD_ELBOW, (-0.1, 0.45), FH_LOAD_ELBOW, 0.15)
        seq.hold((-0.1, 0.45), FH_LOAD_ELBOW, 0.5)
        self.assertEqual(seq.events, [])

    def test_torso_lean_is_ignored(self):
        seq = Sequence(SwingDetector("prawa"))
        for i in range(120):
            t = i / 30.0
            seq.frame(FH_LOAD_WRIST, FH_LOAD_ELBOW, lean=math.sin(t * 2 * math.pi * 1.5) * 0.45)
        for i in range(60):
            t = i / 30.0
            seq.frame(READY_WRIST, READY_ELBOW, lean=math.sin(t * 2 * math.pi * 2.0) * 0.6)
        self.assertEqual(seq.events, [])

    def test_camera_shake_is_ignored(self):
        rng = random.Random(3)
        seq = Sequence(SwingDetector("prawa"))
        for _ in range(150):
            shake = (rng.uniform(-0.05, 0.05), rng.uniform(-0.04, 0.04))
            seq.frame(FH_LOAD_WRIST, FH_LOAD_ELBOW, shake=shake)
        self.assertEqual(seq.events, [])

    def test_low_wrist_visibility_blocks_hit(self):
        seq = Sequence(SwingDetector("prawa"), wrist_visibility=0.2)
        forehand(seq)
        self.assertEqual(seq.events, [])
        self.assertIn("ramie", seq.phases)

    def test_short_swing_is_rejected(self):
        seq = Sequence(SwingDetector("prawa"))
        seq.hold(FH_LOAD_WRIST, FH_LOAD_ELBOW, 0.4)
        seq.move(FH_LOAD_WRIST, FH_LOAD_ELBOW, (0.55, 0.5), (0.45, 0.4), 0.12)
        seq.hold((0.55, 0.5), (0.45, 0.4), 0.5)
        self.assertEqual(seq.events, [])

    def test_slow_swing_is_rejected(self):
        seq = Sequence(SwingDetector("prawa"))
        seq.hold(FH_LOAD_WRIST, FH_LOAD_ELBOW, 0.4)
        seq.move(FH_LOAD_WRIST, FH_LOAD_ELBOW, FH_FINISH_WRIST, FH_FINISH_ELBOW, 1.4)
        seq.hold(FH_FINISH_WRIST, FH_FINISH_ELBOW, 0.4)
        self.assertEqual(seq.events, [])

    def test_back_and_forth_wave_after_preparation_is_rejected(self):
        seq = Sequence(SwingDetector("prawa"))
        seq.hold(FH_LOAD_WRIST, FH_LOAD_ELBOW, 0.4)
        mid_w, mid_e = (0.35, 0.5), (0.4, 0.38)
        for _ in range(3):
            seq.move(FH_LOAD_WRIST, FH_LOAD_ELBOW, mid_w, mid_e, 0.12)
            seq.move(mid_w, mid_e, FH_LOAD_WRIST, FH_LOAD_ELBOW, 0.12)
        self.assertEqual(seq.events, [])

    def test_ready_position_reports_ready(self):
        seq = Sequence(SwingDetector("prawa"))
        state = seq.hold(READY_WRIST, READY_ELBOW, 0.5)
        self.assertEqual(state.phase, "gotowosc")


class LowFrameRateTests(SwingDetectorTests):
    """Kamera laptopa przy słabym świetle daje ok. 10 klatek/s."""

    def setUp(self):
        module = sys.modules[__name__]
        self._original_sequence = module.Sequence
        module.Sequence = functools.partial(self._original_sequence, fps=10.0)

    def tearDown(self):
        sys.modules[__name__].Sequence = self._original_sequence


if __name__ == "__main__":
    unittest.main()
