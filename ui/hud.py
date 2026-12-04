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
