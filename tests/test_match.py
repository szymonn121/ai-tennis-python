import random
import unittest

from game.match import TennisMatch


DT = 1.0 / 60.0


class Bot:
    """Prosty gracz testowy: ustawia się (lub stoi) i zamachuje w dobrym momencie."""

    def __init__(self, match: TennisMatch, player: int, moves: bool, swing_offset: float = 0.25):
        self.match = match
        self.player = player
        self.moves = moves
        self.swing_offset = swing_offset
        self.cooldown = 0.0
        self.rng = random.Random(player * 31 + 7)
        self.offset = swing_offset

    def inputs(self):
        m = self.match
        side = m.side_of(self.player)
        lateral, depth = 0.0, 0.0
        prediction = m.contact_predictions[self.player]
        if self.moves and prediction is not None:
            lateral = prediction[0] - m.forehand_axis(self.player) * 0.7
            stand_y = prediction[1] + side * 0.35
            home = side * m.HOME_DEPTH
            depth = max(-1.0, min(1.0, (home - stand_y) / (side * 2.2)))
        return lateral, depth

    def swing(self):
        m = self.match
        self.cooldown -= DT
        if self.cooldown > 0:
            return None
        if m.phase == "serve" and m.server == self.player and m.phase_timer <= 0:
            self.cooldown = 1.0
            return {"type": "serwis", "speed": 3.4, "direction": 0.0, "confidence": 0.9}
        if m.phase != "rally" or m.hitter != self.player:
            return None
        side = m.side_of(self.player)
        contact_y = m.depths[self.player] - side * 0.35
        signed_dy = (m.ball[1] - contact_y) * -side
        if m.velocity[1] * side > 0 and signed_dy <= self.offset and m.ball[2] < 2.4 and signed_dy > -0.9:
            self.cooldown = 0.8
            # Kolejne uderzenie z innym momentem kontaktu: piłka leci w różne strony.
            self.offset = self.rng.uniform(-0.7, 0.9)
            lateral = (m.ball[0] - m.positions[self.player]) * m.forehand_axis(self.player)
            return {"type": "forehand" if lateral >= 0 else "backhand", "speed": 3.4,
                    "direction": 0.0, "confidence": 0.9}
        return None


def play(match, bots, seconds):
    for _ in range(int(seconds / DT)):
        lateral = [0.0, 0.0]
        depth = [0.0, 0.0]
        swings = {}
        for bot in bots:
            lateral[bot.player], depth[bot.player] = bot.inputs()
            event = bot.swing()
            if event:
                swings[bot.player] = event
        match.update(DT, lateral, swings, 0.0, depth)
        if match.score.match_winner is not None:
            break


class MatchTests(unittest.TestCase):
    def make(self, mode="local", seed=1):
        match = TennisMatch(mode, "normalny")
        match.rng = random.Random(seed)
        return match

    def test_serve_requires_serve_gesture_in_local_mode(self):
        match = self.make()
        play(match, [], 1.0)
        match.update(DT, [0, 0], {0: {"type": "forehand", "speed": 3.0}}, 0.0)
        self.assertEqual(match.phase, "serve")
        match.update(DT, [0, 0], {0: {"type": "serwis", "speed": 3.0, "confidence": 1.0}}, 0.0)
        self.assertEqual(match.phase, "rally")
        self.assertTrue(match.serve_in_flight)

    def test_clean_serve_lands_in_diagonal_box(self):
        bounces = 0
        for seed in range(20):
            match = self.make("ai", seed)
            play(match, [], 1.0)
            match.update(DT, [0, 0], {0: {"type": "serwis", "speed": 4.5, "confidence": 1.0}}, 0.0)
            for _ in range(200):
                was_flight = match.serve_in_flight
                match.update(DT, [0, 0], {}, 0.0)
                if was_flight and not match.serve_in_flight and match.phase == "rally":
                    bounces += 1
                    # Pole "deuce" gracza 1 to lewa strona odbierającego (x < 0).
                    self.assertLess(match.ball[0], 0.1)
                    self.assertGreater(match.ball[1], 0)
                    self.assertLessEqual(match.ball[1], match.SERVICE_Y + 0.1)
                    break
                if match.phase != "rally":
                    break
        self.assertGreaterEqual(bounces, 16)

    def test_ball_out_awards_point_to_opponent(self):
        match = self.make("local")
        match.phase = "rally"
        match.last_striker = 0
        match.hitter = 1
        match.ball = [5.5, 8.0, 0.5]
        match.velocity = [0.0, 1.0, -3.0]
        for _ in range(30):
            match.update(DT, [0, 0], {}, 0.0)
        self.assertEqual(match.score.points, [0, 1])

    def test_net_awards_point_to_opponent(self):
        match = self.make("local")
        match.phase = "rally"
        match.last_striker = 0
        match.hitter = 1
        match.ball = [0.0, -2.0, 0.6]
        match.velocity = [0.0, 8.0, 0.0]
        for _ in range(30):
            match.update(DT, [0, 0], {}, 0.0)
        self.assertEqual(match.score.points, [0, 1])

    def test_swing_without_ball_nearby_misses(self):
        match = self.make("local")
        match.phase = "rally"
        match.last_striker = 1
        match.hitter = 0
        match.ball = [0.0, 6.0, 1.5]
        match.velocity = [0.0, -10.0, 1.0]
        match.update(DT, [0, 0], {0: {"type": "forehand", "speed": 3.5, "confidence": 1}}, 0.0)
        for _ in range(int(0.5 / DT)):
            match.update(DT, [0, 0], {}, 0.0)
        self.assertEqual(match.hitter, 0, "Zamach z daleka nie może odbić piłki")

    def test_rally_between_positioning_players(self):
        match = self.make("local", seed=4)
        bots = [Bot(match, 0, True), Bot(match, 1, True)]
        play(match, bots, 40.0)
        self.assertGreaterEqual(match.rally_hits + sum(match.score.points) + sum(match.score.games), 1)
        hits = 0
        match = self.make("local", seed=5)
        bots = [Bot(match, 0, True), Bot(match, 1, True)]
        for _ in range(int(30 / DT)):
            before = match.rally_hits
            play(match, bots, DT)
            hits += max(0, match.rally_hits - before)
        self.assertGreater(hits, 8, "Gracze ustawiający się powinni wymieniać piłki")

    def test_arm_only_player_loses_to_positioning_player_in_local_mode(self):
        won = [0, 0]
        for seed in range(6):
            match = self.make("local", seed)
            bots = [Bot(match, 0, moves=False), Bot(match, 1, moves=True)]
            start = list(match.score.points)
            for _ in range(int(60 / DT)):
                before_games = sum(match.score.games) + sum(match.score.sets)
                before = list(match.score.points)
                play(match, bots, DT)
                if sum(match.score.games) + sum(match.score.sets) != before_games:
                    winner = 0 if match.last_point_winner == 0 else 1
                    won[winner] += 1
                elif match.score.points != before:
                    won[0 if match.score.points[0] > before[0] else 1] += 1
            del start
        self.assertGreater(won[1], won[0] * 2, f"punkty {won}")

    def test_training_return_counts_as_success(self):
        match = self.make("training", seed=2)
        bot = Bot(match, 0, True)
        messages = []
        for _ in range(int(25 / DT)):
            play(match, [bot], DT)
            if match.message and (not messages or messages[-1] != match.message):
                messages.append(match.message)
        self.assertTrue(any("dobre odbicie" in m for m in messages), messages)


if __name__ == "__main__":
    unittest.main()
