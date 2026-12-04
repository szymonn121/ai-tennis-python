"""Punktacja tenisa: gemy, przewaga, tie-break i mecz do dwóch setów."""

from __future__ import annotations


class TennisScore:
    POINT_NAMES = ("0", "15", "30", "40")

    def __init__(self) -> None:
        self.games = [0, 0]
        self.sets = [0, 0]
        self.set_history: list[tuple[int, int]] = []
        self.points = [0, 0]
        self.tiebreak_points = [0, 0]
        self.server = 0
        self.tiebreak_first_server = 0
        self.match_winner: int | None = None
        self.last_result = ""

    @property
    def in_tiebreak(self) -> bool:
        return self.games == [6, 6]

    @property
    def server_for_point(self) -> int:
        if not self.in_tiebreak:
            return self.server
        played = sum(self.tiebreak_points)
        if played == 0:
            return self.tiebreak_first_server
        switches = 1 + (played - 1) // 2
        return self.tiebreak_first_server ^ (switches % 2)

    @property
    def service_court(self) -> str:
        total = sum(self.tiebreak_points) if self.in_tiebreak else sum(self.points)
        return "deuce" if total % 2 == 0 else "ad"

    def award_point(self, winner: int) -> str:
        if winner not in (0, 1) or self.match_winner is not None:
            return self.last_result
        if self.in_tiebreak:
            self.tiebreak_points[winner] += 1
            self.last_result = f"Punkt dla gracza {winner + 1}"
            a, b = self.tiebreak_points
            if max(a, b) >= 7 and abs(a - b) >= 2:
                self.games = [7, 6] if winner == 0 else [6, 7]
                self._finish_set(winner, next_server=1 - self.tiebreak_first_server)
            return self.last_result

        opponent = 1 - winner
        if self.points[winner] == 4:
            self._win_game(winner)
        elif self.points[opponent] == 4:
            self.points[0] = self.points[1] = 3
            self.last_result = "Równowaga"
        elif self.points[winner] == 3:
            if self.points[opponent] < 3:
                self._win_game(winner)
            else:
                self.points[winner] = 4
                self.last_result = f"Przewaga gracza {winner + 1}"
        else:
            self.points[winner] += 1
            self.last_result = f"Punkt dla gracza {winner + 1}"
        return self.last_result

    def _win_game(self, winner: int) -> None:
        self.games[winner] += 1
        self.points = [0, 0]
        self.server = 1 - self.server
        self.last_result = f"Gem dla gracza {winner + 1}"
        loser = 1 - winner
        if self.games[winner] >= 6 and self.games[winner] - self.games[loser] >= 2:
            self._finish_set(winner)
        elif self.games[winner] == 7:
            self._finish_set(winner)
        elif self.games == [6, 6]:
            self.tiebreak_points = [0, 0]
            self.tiebreak_first_server = self.server
            self.last_result += " • tie-break"

    def _finish_set(self, winner: int, next_server: int | None = None) -> None:
        self.set_history.append((self.games[0], self.games[1]))
        self.sets[winner] += 1
        self.points = [0, 0]
        self.tiebreak_points = [0, 0]
        self.games = [0, 0]
        self.last_result = f"Set dla gracza {winner + 1}"
        if self.sets[winner] == 2:
            self.match_winner = winner
            self.last_result = f"Mecz wygrywa gracz {winner + 1}!"
        elif next_server is not None:
            self.server = next_server

    def score_text(self) -> str:
        if self.in_tiebreak:
            p = self.tiebreak_points
            point_text = f"Tie-break {p[0]} : {p[1]}"
        else:
            p = self.points
            if p[0] >= 3 and p[1] >= 3:
                if p[0] == p[1]:
                    point_text = "Równowaga"
                else:
                    point_text = f"Przewaga {p.index(4) + 1}"
            else:
                point_text = f"{self.POINT_NAMES[min(p[0], 3)]} : {self.POINT_NAMES[min(p[1], 3)]}"
        return f"Sety {self.sets[0]} : {self.sets[1]}    Gemy {self.games[0]} : {self.games[1]}    {point_text}"
