"""Readable match and camera status copy for the desktop HUD."""


def scoreboard_text(match) -> str:
    if match.mode == "training":
        quality = match.last_contact_quality
        extra = f" \u00b7 jako\u015b\u0107 zamachu {round(quality * 100)}%" if quality is not None else ""
        return f"TRENING{extra}"
    server = match.score.server
    server_name = "Ty" if server == 0 else ("Gracz 2" if match.mode == "local" else "AI")
    return f"{match.score.score_text()}\nSerwuje: {server_name} \u00b7 pole: {match.score.service_court}"


def _short_camera_status(raw: str) -> str:
    status = (raw or "").lower()
    if any(token in status for token in ("mediapipe", "opencv", "importerror", "no module", "cannot import")):
        return "\u015bledzenie pozy niedost\u0119pne"
    if "sylwetki" in status or "gracza" in status:
        return "kamera dzia\u0142a; szukam gracza"
    if "oczekiwanie" in status or "uruchamianie" in status:
        return "uruchamiam kamer\u0119"
    if status.startswith("kamera wy") or "zatrzyman" in status:
        return "kamera wy\u0142\u0105czona"
    if "dzia" in status or "tracking" in status:
        return "\u015bledzenie dzia\u0142a"
    return "brak sygna\u0142u z kamery"


def camera_status_text(enabled: bool, hub, local: bool) -> str:
    if not enabled:
        return "kamera wy\u0142\u0105czona"

    player_count = 2 if local else 1
    statuses = [_short_camera_status(hub.camera_status(player)) for player in range(player_count)]
    samples = [hub.latest_for_player(player) for player in range(player_count)]
    if all(status == "\u015bledzenie pozy niedost\u0119pne" for status in statuses):
        return "\u015bledzenie niedost\u0119pne"
    if local:
        if all(samples):
            return "obie pozycje wykryte"
        if any(samples):
            return "wykryto jednego gracza"
        if all(status == "uruchamiam kamer\u0119" for status in statuses):
            return "uruchamiam kamery"
        return "szukam graczy"

    if samples[0] is not None:
        return "zamach wykryty" if samples[0].phase == "zamach" else "gotowo\u015b\u0107 wykryta"
    if statuses[0] == "uruchamiam kamer\u0119":
        return "uruchamiam kamer\u0119"
    if statuses[0] == "kamera wy\u0142\u0105czona":
        return "kamera wy\u0142\u0105czona"
    if statuses[0] == "kamera dzia\u0142a; szukam gracza":
        return "szukam gracza"
    return statuses[0]


PHASE_TEXT = {
    "brak": "BRAK SYLWETKI",
    "ramie": "POKAŻ BARK, ŁOKIEĆ I NADGARSTEK",
    "gotowosc": "GOTOWOŚĆ · PRZYGOTUJ RĘKĘ",
    "zamach": "ZAMACH…",
}
STROKE_TEXT = {"forehand": "FOREHAND", "backhand": "BACKHAND", "serwis": "SERWIS"}
REJECT_TEXT = {
    "BEZ PRZYGOTOWANIA": "Najpierw przygotuj rękę i przytrzymaj pozycję",
    "TRZYMAJ DLUZEJ": "Przytrzymaj pozycję chwilę dłużej",
    "MACHNIECIE TAM I Z POWROTEM": "To było machnięcie · wykonaj jeden zdecydowany zamach",
    "ZA KROTKI ZAMACH": "Za krótki zamach · przeprowadź rękę przez tułów",
    "RUSZ CALYM PRZEDRAMIENIEM": "Rusz całym przedramieniem, nie samą dłonią",
    "ZA WOLNO": "Za wolno · przyspiesz zamach",
    "NIEPEWNY ODCZYT RAMIENIA": "Kamera słabo widzi ramię · popraw ustawienie",
}


REJECT_SHORT = {
    "BEZ PRZYGOTOWANIA": "BEZ PRZYGOTOWANIA",
    "TRZYMAJ DLUZEJ": "PRZYTRZYMAJ DŁUŻEJ",
    "MACHNIECIE TAM I Z POWROTEM": "MACHNIĘCIE · JEDEN ZAMACH",
    "ZA KROTKI ZAMACH": "ZA KRÓTKI ZAMACH",
    "RUSZ CALYM PRZEDRAMIENIEM": "RUSZ CAŁYM PRZEDRAMIENIEM",
    "ZA WOLNO": "ZA WOLNO · SZYBCIEJ",
    "NIEPEWNY ODCZYT RAMIENIA": "SŁABO WIDAĆ RAMIĘ",
}


def reject_text(reason: str) -> str:
    return REJECT_TEXT.get(reason, reason.capitalize())


def phase_text(sample, short: bool = False) -> str:
    """Polski opis stanu zamachu z kamery; ``short`` mieści się pod podglądem w HUD."""
    if sample is None:
        return "BRAK SYLWETKI"
    phase = sample.phase
    stroke = STROKE_TEXT.get(sample.prepared, "")
    if phase == "przygotowanie":
        return f"TRZYMAJ · {stroke} {round(sample.hold_progress * 100)}%"
    if phase == "uzbrojony":
        return f"GOTOWY · {stroke} · UDERZ!"
    if phase == "odbicie":
        return sample.phase_label + " ROZPOZNANY"
    if phase == "odrzucony":
        reason = sample.reject_reason or sample.phase_label
        if short:
            return REJECT_SHORT.get(reason, reason)
        return reject_text(reason).upper()
    if phase == "ramie" and short:
        return "POKAŻ CAŁE RAMIĘ"
    return PHASE_TEXT.get(phase, sample.phase_label)


def _point_names(points: list[int]) -> tuple[str, str, str]:
    a, b = points
    if a >= 3 and b >= 3:
        if a == b:
            return "40", "40", "RÓWNOWAGA"
        return ("AD", "40", "PRZEWAGA") if a > b else ("40", "AD", "PRZEWAGA")
    names = ("0", "15", "30", "40")
    return names[min(a, 3)], names[min(b, 3)], ""


def score_lines(match, local: bool) -> tuple[str, str]:
    """Dwie linie tablicy wyniku: punkty z nazwami oraz sety, gemy i serwis."""
    if match.mode == "training":
        quality = match.last_contact_quality
        detail = f"jakość ostatniego zamachu {round(quality * 100)}%" if quality is not None else "odbijaj piłki podawane przez maszynę"
        return "TRENING", detail.upper()
    names = ("GRACZ 1", "GRACZ 2") if local else ("TY", "AI")
    score = match.score
    if score.in_tiebreak:
        p0, p1 = (str(v) for v in score.tiebreak_points)
        extra = "TIE-BREAK"
    else:
        p0, p1, extra = _point_names(score.points)
    server = score.server_for_point
    left = ("● " if server == 0 else "") + names[0]
    right = names[1] + (" ●" if server == 1 else "")
    court = "PRAWE" if score.service_court == "deuce" else "LEWE"
    sub = f"SETY {score.sets[0]}:{score.sets[1]}  ·  GEMY {score.games[0]}:{score.games[1]}  ·  SERWUJE {names[server]}, {court} POLE"
    if extra:
        sub = extra + "  ·  " + sub
    return f"{left}    {p0} : {p1}    {right}", sub
