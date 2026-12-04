"""Uruchomienie desktopowej gry AI Tennis."""

from __future__ import annotations

import math
import os
import site
import sys
import time
import ctypes
import textwrap

# Keep the Panda3D render surface at the game's 1280x720 design resolution.
# Multiplying this by system DPI enlarges the viewport past the available
# client area on high-DPI displays and clips the menu controls.
WINDOW_DPI_SCALE = 1.0
if os.name == "nt":
    try:
        dpi_result = ctypes.windll.shcore.SetProcessDpiAwareness(2)
        if dpi_result != 0:
            ctypes.windll.user32.SetProcessDPIAware()
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass

# Load MediaPipe before Panda3D's DLLs. A machine-wide TensorFlow in the
# user-site can otherwise break MediaPipe's optional docs import because it
# expects a newer protobuf than the game's pinned local runtime provides.
try:
    _original_sys_path = list(sys.path)
    _user_site = site.getusersitepackages()
    if isinstance(_user_site, str):
        _user_site = os.path.normcase(os.path.abspath(_user_site))
        sys.path[:] = [
            entry for entry in sys.path
            if not entry or os.path.normcase(os.path.abspath(entry)) != _user_site
        ]
    try:
        try:
            import mediapipe as _mediapipe_preload
        except ModuleNotFoundError as exc:
            if exc.name != "mediapipe":
                raise
            # Support installs that intentionally keep all dependencies in user-site.
            sys.path[:] = _original_sys_path
            import mediapipe as _mediapipe_preload
    finally:
        sys.path[:] = _original_sys_path
except Exception:
    _mediapipe_preload = None

try:
    from direct.showbase.ShowBase import ShowBase
    from direct.gui.DirectGui import DirectButton, DGG
    from direct.gui.OnscreenImage import OnscreenImage
    from direct.gui.OnscreenText import OnscreenText
    from panda3d.core import ClockObject, Filename, FontPool, Texture, TextNode, WindowProperties, loadPrcFileData
except ImportError as exc:
    print("Brakuje Panda3D. Zainstaluj zależności poleceniem: py -3.11 -m pip install -r requirements.txt")
    print(f"Szczegóły: {exc}")
    raise SystemExit(1)

from config.settings import load_settings, save_settings
from game.match import TennisMatch
from game.scene import TennisScene
from ui.hud import camera_status_text, phase_text, reject_text, score_lines, scoreboard_text
from ui.theme import CORAL, CREAM, DEEP, INK, MINT, OVERLAY, PANEL, TEAL, YELLOW, color
from ui.widgets import DESIGN_ASPECT, pixel_position, rounded_panel
from vision.tracker import CameraHub, PoseSample


MODES = {"ai": "Gra z AI", "training": "Trening", "tutorial": "Samouczek", "local": "Lokalny multiplayer"}
DIFFICULTIES = ("łatwy", "normalny", "trudny", "ekspert")


class AITennisApp(ShowBase):
    TUTORIAL_STEPS = (
        ("USTAWIENIE W KADRZE", "Stań 1,5–2,5 m od kamery, przodem do niej. Muszą być widoczne barki, biodra, łokieć i nadgarstek."),
        ("RUCH TUŁOWIEM", "Przenieś tułów w lewo, a potem w prawo. Postać na korcie przesuwa się razem z Tobą."),
        ("PRZYGOTOWANIE", "Odprowadź rękę z rakietą na bok i przytrzymaj ją nieruchomo, aż pasek się zapełni."),
        ("FOREHAND", "Ręka po swojej stronie, przytrzymaj, potem szybko przeprowadź ją całym przedramieniem przed tułowiem."),
        ("BACKHAND", "Przenieś rękę na drugą stronę tułowia, przytrzymaj i wykonaj zamach w stronę ręki dominującej."),
        ("SERWIS", "Unieś rękę wysoko nad głowę, przytrzymaj i opuść ją szybko w dół i do przodu."),
    )
    TUTORIAL_REPS = 2

    def __init__(self):
        self.window_size = (round(1280 * WINDOW_DPI_SCALE), round(720 * WINDOW_DPI_SCALE))
        loadPrcFileData("", f"win-size {self.window_size[0]} {self.window_size[1]}")
        super().__init__()
        self.disableMouse()
        font_path = Filename.fromOsSpecific(r"C:\Windows\Fonts\segoeui.ttf")
        bold_font_path = Filename.fromOsSpecific(r"C:\Windows\Fonts\segoeuib.ttf")
        self.ui_font = FontPool.loadFont(str(font_path))
        self.ui_font_bold = FontPool.loadFont(str(bold_font_path))
        if self.ui_font:
            TextNode.setDefaultFont(self.ui_font)
        self.setBackgroundColor(0.035, 0.105, 0.13, 1)
        props = WindowProperties()
        props.setTitle("AI Tennis • gra ruchowa")
        props.setSize(*self.window_size)
        self.win.requestProperties(props)

        self.settings = load_settings()
        self.camera_hub = CameraHub()
        self.scene = TennisScene(self)
        self.match = self._new_match()
        self.visual_event_seen = 0
        self.game_started = False
        self.in_menu = True
        self.menu_mode = "home"
        self.menu_return_mode = "home"
        self.results_visible = False
        self.camera_enabled = False
        self.key_state = {name: False for name in ("left", "right", "forward", "back", "p2_left", "p2_right", "p2_forward", "p2_back")}
        self.latest_samples: dict[int, PoseSample] = {}
        self.last_sample_times = [0.0, 0.0]
        self.camera_movement = [0.0, 0.0]
        self.swing_seen = [0, 0]
        self.auto_centers: list[float | None] = [None, None]
        self.auto_vertical_centers: list[float | None] = [None, None]
        self.last_swing_events: dict[int, dict] = {}
        self.tutorial_active = False
        self.tutorial_complete = False
        self.tutorial_step = 0
        self.tutorial_progress = 0.0
        self.tutorial_move_hold = {"left": 0.0, "right": 0.0}
        self.tutorial_sides_seen = set()
        self.tutorial_reps = 0
        self.tutorial_feedback = ""
        self.tutorial_feedback_until = 0.0
        self.tutorial_status_text = ""
        self.calibration_player: int | None = None
        self.calibration_step = -1
        self.calibration_message = ""
        self.calibration_finished = False
        self.calibration_completed_player: int | None = None
        self.calibration_speeds = {"forehand": [], "backhand": [], "serwis": []}
        self.calibration_reaches = {"forehand": [], "backhand": [], "serwis": []}
        self.camera_startup_checked = False
        self.last_clock = ClockObject.getGlobalClock().getFrameTime()
        self._build_hud()
        self._build_menu()
        self._bind_keys()
        self.camera_hub.refresh_cameras()
        self.taskMgr.add(self._update, "ai-tennis-update")

    def _new_match(self):
        mode = "training" if self.settings["mode"] == "tutorial" else self.settings["mode"]
        match = TennisMatch(mode, self.settings["difficulty"], self.settings["serve_power"],
                            hands=list(self.settings["dominant_hand"]))
        if hasattr(self, "scene"):
            self.scene.set_hands(self.settings["dominant_hand"])
        return match

    def _reset_tutorial(self):
        self.tutorial_active = self.settings["mode"] == "tutorial"
        self.tutorial_complete = False
        self.tutorial_step = 0
        self.tutorial_progress = 0.0
        self.tutorial_reps = 0
        self.tutorial_feedback = ""
        self.tutorial_feedback_until = 0.0
        self.tutorial_move_hold = {"left": 0.0, "right": 0.0}
        self.tutorial_sides_seen = set()
        self.match.feeding_paused = self.tutorial_active

    def _advance_tutorial(self):
        self.tutorial_step += 1
        self.tutorial_progress = 0.0
        self.tutorial_reps = 0
        self.tutorial_move_hold = {"left": 0.0, "right": 0.0}
        self.tutorial_sides_seen = set()
        self._tutorial_say("Zaliczone! Następne ćwiczenie.", 1.6)
        if self.tutorial_step >= len(self.TUTORIAL_STEPS):
            self.tutorial_active = False
            self.tutorial_complete = True
            self.match.feeding_paused = False
            self.match.message = "Samouczek ukończony. Teraz odbijaj piłki podawane przez maszynę."
            self.match.message_until = self.match.time + 8.0

    def _build_hud(self):
        self.hud_frame = self.aspect2d.attachNewNode("match-hud")
        parent = self.hud_frame
        # Górny pasek bez pełnej belki: kort jest widoczny między elementami.
        self._ui_panel(parent, 112, 44, 176, 48, INK, 24, "hud-logo", 30)
        self._ui_text("AI TENNIS", 112, 52, 21, CREAM, TextNode.ACenter, True, parent, 32)
        self._ui_panel(parent, 640, 46, 600, 76, INK, 20, "hud-score-card", 30)
        self.score_label = self._ui_text("", 640, 46, 25, CREAM, TextNode.ACenter, True, parent, 33)
        self.score_sub_label = self._ui_text("", 640, 72, 12, MINT, TextNode.ACenter, True, parent, 33)
        self._ui_panel(parent, 1012, 44, 216, 48, TEAL, 24, "hud-camera-chip", 30)
        self.status_dot = self._ui_panel(parent, 928, 44, 12, 12, CORAL, 6, "hud-status-dot", 32)
        self.status_label = self._ui_text("", 1020, 49, 12, CREAM, TextNode.ACenter, True, parent, 33)
        self.pause_button = self._ui_button(parent, 1196, 44, 132, 48, "PAUZA · ESC", self._toggle_menu, TEAL, CREAM, 14, 24)

        # Karta komunikatów w lewym dolnym rogu (poza kortem i zawodnikiem).
        self.hud_feedback_panel = self._ui_panel(parent, 162, 652, 284, 96, YELLOW, 18, "hud-feedback-card", 31)
        self.message_label = self._ui_text("", 162, 640, 14, INK, TextNode.ACenter, True, parent, 33)

        # Karta samouczka: tytuł, instrukcja, postęp i odczyt z kamery.
        self.tutorial_card = parent.attachNewNode("tutorial-card")
        tc = self.tutorial_card
        self._ui_panel(tc, 168, 548, 300, 300, INK, 20, "tutorial-panel", 31)
        self.tutorial_title = self._ui_text("", 36, 428, 18, YELLOW, TextNode.ALeft, True, tc, 33)
        self.tutorial_text = self._ui_text("", 36, 456, 13, CREAM, TextNode.ALeft, False, tc, 33)
        self.tutorial_bar_bg = self._ui_panel(tc, 168, 578, 264, 12, DEEP, 6, "tutorial-bar", 32)
        self.tutorial_bar = self._ui_panel(tc, 168, 578, 264, 12, YELLOW, 6, "tutorial-bar-fill", 33)
        self.tutorial_status = self._ui_text("", 36, 610, 12, MINT, TextNode.ALeft, True, tc, 33)
        self.tutorial_feedback_label = self._ui_text("", 36, 662, 13, CORAL, TextNode.ALeft, True, tc, 33)
        self.tutorial_card.hide()
        self.hud_frame.hide()

        self.preview_textures = [Texture("camera-preview-1"), Texture("camera-preview-2")]
        self.hud_preview_textures = self.preview_textures
        self.preview_frame_ids = [-1, -1]
        preview_path = os.path.join(os.path.dirname(__file__), "game", "assets", "ui", "menu-court-background.png")
        # Podglądy kamer 4:3 w prawym dolnym rogu; w trybie 2 graczy jeden nad drugim.
        self.hud_previews = []
        for index, center_y in enumerate((604, 386)):
            node = parent.attachNewNode(f"hud-preview-{index}")
            accent = (TEAL, CORAL)[index]
            self._ui_panel(node, 1166, center_y, 204, 206, DEEP, 16, f"hud-preview-panel-{index}", 31)
            self._ui_panel(node, 1074, center_y - 89, 10, 10, accent, 5, f"hud-preview-dot-{index}", 34)
            title = self._ui_text(f"GRACZ {index + 1}", 1084, center_y - 84, 11, MINT, TextNode.ALeft, True, node, 34)
            image = self._ui_image(node, preview_path, 1166, center_y - 2, 184, 138, 33)
            placeholder = self._ui_text("", 1166, center_y, 12, CREAM, TextNode.ACenter, True, node, 34, wordwrap=14)
            phase = self._ui_text("", 1166, center_y + 90, 12, YELLOW, TextNode.ACenter, True, node, 34)
            node.hide()
            self.hud_previews.append({"node": node, "title": title, "image": image, "placeholder": placeholder, "phase": phase})

    def _pixel_pos(self, x: float, y: float) -> tuple[float, float]:
        return pixel_position(DESIGN_ASPECT, x, y)

    def _ui_panel(self, parent, x, y, width, height, fill, radius, name, layer=10):
        return rounded_panel(parent, DESIGN_ASPECT, x, y, width, height, radius, fill, name, layer)

    def _ui_text(self, value, x, y, size, fill, align=TextNode.ALeft, bold=False,
                 parent=None, layer=20, may_change=True, wordwrap=None):
        px, pz = self._pixel_pos(x, y)
        label = OnscreenText(
            text=value,
            parent=parent or self.aspect2d,
            pos=(px, pz),
            scale=size / 360.0,
            align=align,
            fg=fill,
            font=self.ui_font_bold if bold and self.ui_font_bold else self.ui_font,
            shadow=(0, 0, 0, 0),
            mayChange=may_change,
            wordwrap=wordwrap,
        )
        label.setBin("fixed", layer)
        return label

    def _ui_button(self, parent, x, y, width, height, label, command, fill, text_fill,
                   text_size=20, radius=18, name="button", layer=34):
        panel = self._ui_panel(parent, x, y, width, height, fill, radius, f"{name}-panel", layer)
        px, pz = self._pixel_pos(x, y)
        button = DirectButton(
            parent=parent,
            text="",
            command=command,
            pos=(px, 0, pz),
            scale=1,
            frameSize=(-width / 720.0, width / 720.0, -height / 720.0, height / 720.0),
            frameColor=(0, 0, 0, 0),
            relief=DGG.FLAT,
            rolloverSound=None,
            clickSound=None,
        )
        button.setBin("fixed", layer + 1)
        button.setDepthTest(False)
        button.setDepthWrite(False)
        text_label = self._ui_text(label, x, y + text_size * 0.28, text_size, text_fill,
                                   TextNode.ACenter, True, parent, layer + 2) if label else None
        return {"widget": button, "panel": panel, "label": text_label}

    @staticmethod
    def _show_button(item, show=True):
        if not item:
            return
        for part in item.values():
            if part is not None:
                part.show() if show else part.hide()

    @staticmethod
    def _set_button(item, label=None, fill=None, text_fill=None):
        if label is not None and item.get("label") is not None:
            item["label"].setText(label)
        if fill is not None:
            item["panel"].setColor(*fill)
        if text_fill is not None and item.get("label") is not None:
            item["label"].setFg(text_fill)

    def _ui_image(self, parent, image_path, x, y, width, height, layer=18):
        px, pz = self._pixel_pos(x, y)
        texture = self.loader.loadTexture(Filename.fromOsSpecific(str(image_path)))
        if texture is None:
            raise OSError(f"Nie można wczytać obrazu: {image_path}")
        image = OnscreenImage(
            image=texture,
            parent=parent,
            pos=(px, 0, pz),
            scale=(width / 720.0, 1, height / 720.0),
        )
        image.setBin("fixed", layer)
        return image

    def _build_menu(self):
        self.menu_frame = self.aspect2d.attachNewNode("menu-ui-root")
        background_path = os.path.join(os.path.dirname(__file__), "game", "assets", "ui", "menu-court-background.png")
        # Lekko powiększone tło ukrywa jasny pasek na dolnej krawędzi grafiki.
        self.menu_backdrop = self._ui_image(self.menu_frame, background_path, 640, 352, 1300, 736, -2)

        self.home_screen = self.menu_frame.attachNewNode("home-screen")
        self.camera_screen = self.menu_frame.attachNewNode("camera-screen")
        self.pause_screen = self.menu_frame.attachNewNode("pause-screen")
        self.results_screen = self.menu_frame.attachNewNode("results-screen")

        self._build_home_screen()
        self._build_camera_screen()
        self._build_pause_screen()
        self._build_results_screen()
        self.menu_frame.show()
        self._show_menu_screen("home")
        self._sync_menu()

    def _build_home_screen(self):
        parent = self.home_screen
        self._ui_panel(parent, 640, 63, 1280, 126, INK, 0, "home-header", 5)
        self._ui_text("AI TENNIS", 52, 65, 48, CREAM, TextNode.ALeft, True, parent, 12)
        self._ui_text("ZŁAP PIŁKĘ RUCHEM. UDERZAJ ZAMACHEM.", 55, 102, 18, MINT, TextNode.ALeft, True, parent, 12)
        self._ui_panel(parent, 1143, 62, 186, 44, TEAL, 23, "motion-badge", 8)
        self._ui_panel(parent, 1064, 55, 12, 12, CORAL, 6, "motion-dot", 12)
        self.motion_badge = self._ui_text("TRYB RUCHOWY", 1151, 58, 14, CREAM, TextNode.ACenter, True, parent, 13)

        card_data = (
            ("ai", "MECZ Z AI", "RYWAL CZEKA NA KORT"),
            ("training", "TRENING", "DOSKONAL SWÓJ ZAMACH"),
            ("tutorial", "SAMOUCZEK", "NAUKA KROK PO KROKU"),
            ("local", "2 GRACZY", "GRAJCIE RAZEM"),
        )
        self.mode_buttons = {}
        self.mode_panels = {}
        self.mode_labels = {}
        self.mode_subtitles = {}
        for index, (key, title, subtitle) in enumerate(card_data):
            x = (175, 485, 795, 1105)[index]
            fill = YELLOW if self.settings["mode"] == key else DEEP
            item = self._ui_button(parent, x, 448, 280, 184, "", lambda mode=key: self._choose_mode(mode), fill, INK, 22, 22, f"mode-{key}", 10)
            self.mode_buttons[key] = item["widget"]
            self.mode_panels[key] = item["panel"]
            self.mode_labels[key] = self._ui_text(title, x - 62, 417, 19, INK if self.settings["mode"] == key else CREAM, TextNode.ALeft, True, parent, 16)
            self.mode_subtitles[key] = self._ui_text(subtitle, x - 116, 475, 11, INK if self.settings["mode"] == key else MINT, TextNode.ALeft, True, parent, 16)
            self._ui_panel(parent, x - 105, 407, 46, 46, CORAL if index == 0 else YELLOW, 23, f"mode-ball-{index}", 15)

        self.difficulty_button = self._ui_button(parent, 143, 617, 182, 72, "", self._cycle_difficulty, TEAL, CREAM, 13, 17, "difficulty", 10)
        self.difficulty_label = self._ui_text("POZIOM · NORMALNY", 143, 622, 13, CREAM, TextNode.ACenter, True, parent, 16)
        self.movement_button = self._ui_button(parent, 356, 617, 206, 72, "", self._cycle_movement, TEAL, CREAM, 13, 17, "movement-control", 10)
        self.movement_label = self._ui_text("RUCH · PRZECHYŁ", 356, 622, 13, CREAM, TextNode.ACenter, True, parent, 16)
        self.serve_power_button = self._ui_button(parent, 593, 617, 212, 72, "", self._cycle_serve_power, TEAL, CREAM, 13, 17, "serve-power", 10)
        self.serve_power_label = self._ui_text("SERW · ZRÓWNOWAŻONY", 593, 622, 12, CREAM, TextNode.ACenter, True, parent, 16)
        self.camera_setup_button = self._ui_button(parent, 839, 617, 194, 72, "", self._open_camera_setup, TEAL, CREAM, 13, 17, "camera-settings", 10)
        self.camera_setup_label = self._ui_text("KAMERY · USTAW", 839, 622, 13, CREAM, TextNode.ACenter, True, parent, 16)
        self.start_button = self._ui_button(parent, 1098, 617, 320, 72, "", self._start_game, YELLOW, INK, 20, 18, "start-game", 10)
        self.start_label = self._ui_text("ROZPOCZNIJ   →", 1098, 623, 19, INK, TextNode.ACenter, True, parent, 16)
        self.home_status = self._ui_text("KAMERA WYŁĄCZONA  ·  KLAWIATURA DOSTĘPNA", 52, 692, 13, CREAM, TextNode.ALeft, True, parent, 16)

    def _build_camera_screen(self):
        parent = self.camera_screen
        self._ui_panel(parent, 640, 360, 1280, 720, OVERLAY, 0, "camera-screen-backdrop", 2)
        self._ui_panel(parent, 640, 60, 1280, 120, INK, 0, "camera-header", 5)
        self._ui_text("USTAWIENIA KAMERY", 52, 62, 40, CREAM, TextNode.ALeft, True, parent, 12)
        self._ui_text("PODGLĄD  ·  WYBÓR URZĄDZENIA  ·  KALIBRACJA", 54, 98, 15, MINT, TextNode.ALeft, True, parent, 12)
        self.camera_back_button = self._ui_button(parent, 1182, 60, 150, 48, "WRÓĆ  ·  ESC", self._close_camera_setup, TEAL, CREAM, 14, 22, "camera-back", 20)
        self.camera_card_panels = []
        self.preview_frames = []
        self.preview_images = []
        self.preview_labels = []
        self.camera_card_labels = []
        self.camera_statuses = []
        self.preview_phase_labels = []
        preview_path = os.path.join(os.path.dirname(__file__), "game", "assets", "ui", "menu-court-background.png")
        for index, x in enumerate((332, 948)):
            self.camera_card_panels.append(self._ui_panel(parent, x, 333, 576, 384, DEEP, 20, f"camera-card-{index}", 8))
            self.camera_card_labels.append(self._ui_text(f"GRACZ {index+1}", x, 171, 16, CREAM, TextNode.ACenter, True, parent, 16))
            self.preview_frames.append(self._ui_panel(parent, x, 296, 526, 220, INK, 12, f"preview-frame-{index}", 10))
            # Obraz 4:3 bez zniekształceń.
            image = self._ui_image(parent, preview_path, x, 296, 280, 210, 14)
            image.hide()
            self.preview_images.append(image)
            self.preview_labels.append(self._ui_text(f"KAMERA {index+1}\nBRAK SYGNAŁU", x, 288, 18, MINT, TextNode.ACenter, True, parent, 17))
            self.preview_phase_labels.append(self._ui_text("", x, 420, 13, YELLOW, TextNode.ACenter, True, parent, 17))
            self.camera_card_labels[-1].setBin("fixed", 17)

        self.camera1_button = self._ui_button(parent, 205, 452, 210, 46, "", lambda: self._cycle_camera(1), TEAL, CREAM, 15, 15, "camera-one", 20)
        self.camera1_label = self._ui_text("KAMERA 1  ·  0", 205, 457, 14, CREAM, TextNode.ACenter, True, parent, 26)
        self.hand1_button = self._ui_button(parent, 458, 452, 210, 46, "", lambda: self._toggle_hand(0), TEAL, CREAM, 15, 15, "hand-one", 20)
        self.hand1_label = self._ui_text("RĘKA 1  ·  PRAWA", 458, 457, 14, CREAM, TextNode.ACenter, True, parent, 26)
        self.calibrate1_button = self._ui_button(parent, 332, 502, 300, 42, "KALIBRUJ GRACZA 1", lambda: self._begin_calibration(0), YELLOW, INK, 14, 16, "calibrate-one", 20)
        self.camera2_button = self._ui_button(parent, 821, 452, 210, 46, "", lambda: self._cycle_camera(2), TEAL, CREAM, 15, 15, "camera-two", 20)
        self.camera2_label = self._ui_text("KAMERA 2  ·  1", 821, 457, 14, CREAM, TextNode.ACenter, True, parent, 26)
        self.hand2_button = self._ui_button(parent, 1074, 452, 210, 46, "", lambda: self._toggle_hand(1), TEAL, CREAM, 15, 15, "hand-two", 20)
        self.hand2_label = self._ui_text("RĘKA 2  ·  PRAWA", 1074, 457, 14, CREAM, TextNode.ACenter, True, parent, 26)
        self.calibrate2_button = self._ui_button(parent, 948, 502, 300, 42, "KALIBRUJ GRACZA 2", lambda: self._begin_calibration(1), YELLOW, INK, 14, 16, "calibrate-two", 20)

        self.shared_button = self._ui_button(parent, 160, 590, 240, 58, "", self._toggle_shared_camera, TEAL, CREAM, 14, 18, "shared-camera", 20)
        self.shared_label = self._ui_text("JEDNA KAMERA · LEWA / PRAWA", 160, 596, 12, CREAM, TextNode.ACenter, True, parent, 26)
        self.mirror_button = self._ui_button(parent, 400, 590, 220, 58, "", self._toggle_mirror_camera, TEAL, CREAM, 14, 18, "mirror-camera", 20)
        self.mirror_label = self._ui_text("LUSTRO · WŁĄCZONE", 400, 596, 12, CREAM, TextNode.ACenter, True, parent, 26)
        self.rotate_button = self._ui_button(parent, 622, 590, 204, 58, "", self._toggle_rotate_camera, TEAL, CREAM, 14, 18, "rotate-camera", 20)
        self.rotate_label = self._ui_text("OBRÓT 180° · NIE", 622, 596, 12, CREAM, TextNode.ACenter, True, parent, 26)
        self.refresh_button = self._ui_button(parent, 830, 590, 192, 58, "ODŚWIEŻ LISTĘ", self._refresh_cameras, TEAL, CREAM, 13, 18, "refresh-cameras", 20)
        self.camera_button = self._ui_button(parent, 1080, 590, 284, 58, "", self._toggle_cameras, YELLOW, INK, 16, 18, "toggle-camera", 20)
        self.camera_button_label = self._ui_text("WŁĄCZ ŚLEDZENIE", 1080, 597, 15, INK, TextNode.ACenter, True, parent, 26)
        self.menu_status = self._ui_text("", 640, 662, 13, MINT, TextNode.ACenter, False, parent, 24, wordwrap=116)

        self.calibration_overlay = parent.attachNewNode("calibration-overlay")
        self._ui_panel(self.calibration_overlay, 640, 360, 1280, 720, OVERLAY, 0, "calibration-dim", 40)
        self._ui_panel(self.calibration_overlay, 640, 360, 780, 408, INK, 24, "calibration-card", 42)
        self.calibration_heading = self._ui_text("KALIBRACJA  ·  GRACZ 1", 640, 220, 32, CREAM, TextNode.ACenter, True, self.calibration_overlay, 45)
        self._ui_text("Stań w kadrze, potem wykonaj każdy zamach: przygotuj, przytrzymaj, uderz.", 640, 268, 16, MINT, TextNode.ACenter, False, self.calibration_overlay, 45)
        self.calibration_steps = []
        for index, (name, x) in enumerate(zip(("GOTOWOŚĆ", "FOREHAND", "BACKHAND", "SERWIS"), (376, 552, 728, 904))):
            item = self._ui_button(self.calibration_overlay, x, 320, 148, 48, name, lambda: None, DEEP, MINT, 12, 17, f"calibration-step-{index}", 45)
            self.calibration_steps.append(item)
            item["widget"]["state"] = DGG.DISABLED
        self.calibration_instruction = self._ui_text("", 640, 404, 19, YELLOW, TextNode.ACenter, True, self.calibration_overlay, 46, wordwrap=64)
        self.calibration_progress = self._ui_text("", 640, 444, 15, CREAM, TextNode.ACenter, False, self.calibration_overlay, 46)
        self.calibration_cancel_button = self._ui_button(self.calibration_overlay, 640, 518, 340, 54, "ANULUJ KALIBRACJĘ", self._cancel_calibration, YELLOW, INK, 17, 18, "cancel-calibration", 47)
        self.calibration_overlay.hide()

    def _build_pause_screen(self):
        parent = self.pause_screen
        self._ui_panel(parent, 640, 360, 1280, 720, OVERLAY, 0, "pause-dim", 2)
        self._ui_panel(parent, 640, 360, 520, 552, INK, 24, "pause-card", 8)
        self._ui_text("PAUZA", 640, 155, 44, CREAM, TextNode.ACenter, True, parent, 14)
        self.pause_score = self._ui_text("", 640, 196, 14, MINT, TextNode.ACenter, True, parent, 14)
        self.resume_button = self._ui_button(parent, 640, 274, 374, 68, "WRÓĆ DO MECZU", self._return_to_game, YELLOW, INK, 19, 18, "resume-game", 15)
        self.pause_camera_button = self._ui_button(parent, 640, 365, 374, 62, "USTAWIENIA KAMERY", self._open_camera_setup, TEAL, CREAM, 17, 18, "pause-camera", 15)
        self.pause_restart_button = self._ui_button(parent, 640, 450, 374, 62, "ROZPOCZNIJ PONOWNIE", self._restart_from_pause, TEAL, CREAM, 17, 18, "pause-restart", 15)
        self.pause_home_button = self._ui_button(parent, 640, 535, 374, 62, "MENU GŁÓWNE", self._go_home, TEAL, CREAM, 17, 18, "pause-home", 15)

    def _build_results_screen(self):
        parent = self.results_screen
        self._ui_panel(parent, 640, 360, 1280, 720, OVERLAY, 0, "results-dim", 2)
        self._ui_panel(parent, 640, 360, 746, 514, INK, 24, "results-card", 8)
        self._ui_panel(parent, 640, 188, 74, 74, YELLOW, 37, "results-ball", 10)
        self.result_heading = self._ui_text("MECZ WYGRANY", 640, 285, 42, CREAM, TextNode.ACenter, True, parent, 14)
        self.result_subtitle = self._ui_text("Świetna gra. Twój zamach rozstrzygnął spotkanie.", 640, 337, 16, MINT, TextNode.ACenter, False, parent, 14)
        self._ui_panel(parent, 640, 423, 432, 96, DEEP, 18, "results-score-panel", 10)
        self._ui_text("WYNIK SETÓW", 640, 401, 13, MINT, TextNode.ACenter, True, parent, 14)
        self.result_score = self._ui_text("", 640, 455, 30, YELLOW, TextNode.ACenter, True, parent, 14)
        self.replay_button = self._ui_button(parent, 504, 550, 244, 68, "REWANŻ", self._replay_match, YELLOW, INK, 19, 18, "replay", 15)
        self.results_home_button = self._ui_button(parent, 777, 550, 244, 68, "MENU GŁÓWNE", self._go_home, TEAL, CREAM, 17, 18, "results-home", 15)

    def _show_menu_screen(self, mode):
        self.menu_mode = mode
        self.in_menu = True
        for name, screen in (("home", self.home_screen), ("camera", self.camera_screen), ("pause", self.pause_screen), ("results", self.results_screen)):
            screen.show() if name == mode else screen.hide()
        self.menu_backdrop.show() if mode == "home" or (mode == "camera" and not self.game_started) else self.menu_backdrop.hide()
        if mode != "camera":
            self.calibration_overlay.hide()
        self.menu_frame.show()

    def _bind_keys(self):
        for key, state in (("a", "left"), ("arrow_left", "left"), ("d", "right"), ("arrow_right", "right"), ("w", "forward"), ("arrow_up", "forward"), ("s", "back"), ("arrow_down", "back"), ("j", "p2_left"), ("l", "p2_right"), ("i", "p2_forward"), ("k", "p2_back")):
            self.accept(key, self._set_key, [state, True])
            self.accept(key + "-up", self._set_key, [state, False])
        self.accept("space", self._keyboard_swing, [0])
        self.accept("enter", self._enter_action)
        self.accept("escape", self._toggle_menu)
        self.accept("r", self._reset_match)
        self.accept("h", self._toggle_hand, [0])
        self.accept("shift-h", self._toggle_hand, [1])
        self.accept("1", self._demo_point, [0])
        self.accept("2", self._demo_point, [1])

    def _set_key(self, name: str, value: bool):
        self.key_state[name] = value

    def _cycle_mode(self):
        modes = list(MODES)
        index = modes.index(self.settings["mode"])
        self.settings["mode"] = modes[(index + 1) % len(modes)]
        self._save()
        if self.camera_enabled:
            self._restart_cameras()
        self._sync_menu()

    def _choose_mode(self, mode: str):
        if mode not in MODES or self.settings["mode"] == mode:
            return
        self.settings["mode"] = mode
        self._save()
        if self.camera_enabled:
            self._restart_cameras()
        self._sync_menu()

    def _cycle_difficulty(self):
        index = DIFFICULTIES.index(self.settings["difficulty"])
        self.settings["difficulty"] = DIFFICULTIES[(index + 1) % len(DIFFICULTIES)]
        self._save()
        self._sync_menu()

    def _cycle_movement(self):
        self.settings["movement_control"] = "position" if self.settings["movement_control"] == "lean" else "lean"
        self._save()
        self._sync_menu()

    def _cycle_serve_power(self):
        levels = ("control", "balanced", "power")
        index = levels.index(self.settings["serve_power"])
        self.settings["serve_power"] = levels[(index + 1) % len(levels)]
        self._save()
        self._sync_menu()

    def _cycle_camera(self, player: int):
        key = f"camera_{player}"
        self.settings[key] = (self.settings[key] + 1) % 8
        self._save()
        if self.camera_enabled:
            self._restart_cameras()
        self._sync_menu()

    def _toggle_shared_camera(self):
        self.settings["shared_camera"] = not self.settings["shared_camera"]
        self._save()
        if self.camera_enabled:
            self._restart_cameras()
        self._sync_menu()

    def _toggle_mirror_camera(self):
        self.settings["mirror_preview"] = not self.settings["mirror_preview"]
        self._save()
        if self.camera_enabled:
            self._restart_cameras()
        self._sync_menu()

    def _toggle_cameras(self):
        if self.camera_enabled:
            self.camera_hub.stop()
            self.camera_enabled = False
            for image in self.preview_images:
                image.hide()
            self.menu_status.setText("Podgląd i śledzenie kamer zatrzymane.")
        else:
            self._restart_cameras()
        self._sync_menu()

    def _restart_cameras(self):
        for image in self.preview_images:
            image.hide()
        self.swing_seen = [0, 0]
        self.last_sample_times = [0.0, 0.0]
        self.latest_samples.clear()
        self.auto_centers = [None, None]
        self.auto_vertical_centers = [None, None]
        self.last_swing_events.clear()
        self.camera_hub.start(
            self.settings["camera_1"],
            self.settings["camera_2"],
            self.settings["shared_camera"],
            self.settings["mirror_preview"],
            self.settings["dominant_hand"],
            local_multiplayer=self.settings["mode"] == "local",
            rotate_180=self.settings["rotate_camera_180"],
        )
        self.camera_enabled = True

    def _refresh_cameras(self):
        if self.camera_enabled:
            self.menu_status.setText("Zatrzymaj podgląd przed odświeżeniem listy kamer.")
            return
        self.camera_hub.refresh_cameras()
        self.menu_status.setText("Szukam kamer 0–7…")

    def _begin_calibration(self, player: int):
        if player == 1 and self.settings["mode"] != "local":
            self.menu_status.setText("Wybierz lokalny multiplayer, aby kalibrować gracza 2.")
            return
        if not self.camera_enabled:
            self.menu_status.setText("Najpierw włącz podgląd kamer, a potem rozpocznij kalibrację.")
            return
        self.calibration_player = player
        self.calibration_step = 0
        self.calibration_finished = False
        self.calibration_completed_player = player
        self.calibration_message = "Stań w gotowości, w całości lub prawie w całości w kadrze."
        self.calibration_step_time = time.monotonic()
        self.calibration_speeds = {"forehand": [], "backhand": [], "serwis": []}
        self.calibration_reaches = {"forehand": [], "backhand": [], "serwis": []}
        self._sync_menu()

    def _update_calibration(self, player: int, sample: PoseSample, event: dict | None):
        if self.calibration_player != player:
            return
        if self.calibration_step == 0 and time.monotonic() - self.calibration_step_time >= 2.0:
            self.settings["calibration"][player] = {
                "center_x": round(sample.center_x, 5),
                "center_y": round(sample.center_y, 5),
                "torso_height": round(sample.torso_height, 5),
                "timestamp": int(time.time()),
            }
            self.calibration_step = 1
            self.calibration_message = "Kalibracja 1/3: wykonaj szybki forehand."
            self._save()
            self._sync_menu()
            return
        if not event or self.calibration_step < 1:
            return
        expected = ("forehand", "backhand", "serwis")[self.calibration_step - 1]
        if event["type"] != expected:
            self.calibration_message = f"Oczekuję na {expected}. Wykonaj ten zamach wyraźniej."
            self._sync_menu()
            return
        self.calibration_speeds[expected].append(event.get("raw_speed", event["speed"]))
        self.calibration_reaches[expected].append(event.get("raw_reach", 1.0))
        self.calibration_step += 1
        if self.calibration_step <= 3:
            next_name = ("forehand", "backhand", "serwis")[self.calibration_step - 1]
            self.calibration_message = f"Kalibracja {self.calibration_step}/3: wykonaj {next_name}."
        else:
            calibration = self.settings["calibration"][player]
            calibration["swing_speed"] = {name: round(sum(values) / len(values), 3) if values else 0.0 for name, values in self.calibration_speeds.items()}
            calibration["swing_reach"] = {name: round(sum(values) / len(values), 3) if values else 1.0 for name, values in self.calibration_reaches.items()}
            self.calibration_player = None
            self.calibration_completed_player = player
            self.calibration_finished = True
            self.calibration_message = f"Kalibracja gracza {player + 1} zakończona."
            self._save()
        self._sync_menu()

    def _sync_menu(self):
        found = self.camera_hub.detected_cameras
        for key, button in self.mode_buttons.items():
            selected = self.settings["mode"] == key
            fill = YELLOW if selected else DEEP
            self.mode_panels[key].setColor(*fill)
            self.mode_labels[key].setFg(INK if selected else CREAM)
            self.mode_subtitles[key].setFg(INK if selected else MINT)

        difficulty = self.settings["difficulty"].upper()
        self.difficulty_label.setText(f"POZIOM   ·   {difficulty}")
        movement_name = "PRZECHYŁ" if self.settings["movement_control"] == "lean" else "POZYCJA"
        self.movement_label.setText(f"RUCH · {movement_name}")
        serve_names = {"control": "DOKŁADNY", "balanced": "ZRÓWNOWAŻONY", "power": "MOCNY"}
        self.serve_power_label.setText(f"SERW · {serve_names[self.settings['serve_power']]}")
        self.camera1_label.setText(f"KAMERA 1  ·  {self.settings['camera_1']}" + ("  OK" if self.settings["camera_1"] in found else ""))
        shared_local_camera = self.settings["mode"] == "local" and self.settings["shared_camera"]
        camera_2_source = self.settings["camera_1"] if shared_local_camera else self.settings["camera_2"]
        camera_2_prefix = "WSPÓLNA KAMERA" if shared_local_camera else "KAMERA 2"
        self.camera2_label.setText(
            f"{camera_2_prefix}  ·  {camera_2_source}"
            + ("  OK" if camera_2_source in found else "")
        )
        camera_1 = self.settings["camera_1"]
        camera_1_name = self.camera_hub.camera_names.get(camera_1)
        camera_1_title = f"GRACZ 1  ·  {camera_1_name}" if camera_1_name else f"GRACZ 1  ·  KAMERA {camera_1}  ·  NIE WYKRYTO"
        self.camera_card_labels[0].setText(camera_1_title)
        if self.settings["mode"] == "local":
            shared_source = self.settings["camera_1"] if (
                self.settings["shared_camera"] or self.settings["camera_1"] == self.settings["camera_2"]
            ) else self.settings["camera_2"]
            camera_2_name = self.camera_hub.camera_names.get(shared_source)
            camera_2_title = (
                f"GRACZ 2  ·  WSPÓLNA  ·  {camera_2_name}"
                if self.settings["shared_camera"] and camera_2_name
                else f"GRACZ 2  ·  {camera_2_name}"
                if camera_2_name
                else f"GRACZ 2  ·  KAMERA {shared_source}  ·  NIE WYKRYTO"
            )
        else:
            camera_2_title = "GRACZ 2  ·  TRYB LOKALNY"
        self.camera_card_labels[1].setText(camera_2_title)
        self.hand1_label.setText(f"RĘKA 1  ·  {self.settings['dominant_hand'][0].upper()}")
        self.hand2_label.setText(f"RĘKA 2  ·  {self.settings['dominant_hand'][1].upper()}")
        self.shared_label.setText("JEDNA KAMERA  ·  LEWA / PRAWA" if self.settings["shared_camera"] else "OSOBNA KAMERA DLA GRACZA 2")
        self.mirror_label.setText("LUSTRO · WŁĄCZONE" if self.settings["mirror_preview"] else "LUSTRO · WYŁĄCZONE")
        self.rotate_label.setText("OBRÓT 180° · TAK" if self.settings["rotate_camera_180"] else "OBRÓT 180° · NIE")
        self.camera_button_label.setText("ZATRZYMAJ ŚLEDZENIE" if self.camera_enabled else "WŁĄCZ ŚLEDZENIE")
        self.camera_button["panel"].setColor(*(TEAL if self.camera_enabled else YELLOW))
        self.camera_button_label.setFg(CREAM if self.camera_enabled else INK)
        self.refresh_button["widget"]["state"] = DGG.DISABLED if self.camera_enabled else DGG.NORMAL

        local = self.settings["mode"] == "local"
        for item in (self.camera2_button, self.hand2_button, self.calibrate2_button):
            self._show_button(item, local)
        self.camera2_label.show() if local else self.camera2_label.hide()
        self.camera2_button["widget"]["state"] = (
            DGG.DISABLED if local and self.settings["shared_camera"] else DGG.NORMAL
        )
        self.hand2_label.show() if local else self.hand2_label.hide()
        self.shared_label.show() if local else self.shared_label.hide()
        self.camera_card_panels[1].show()
        self.preview_frames[1].show()
        self.camera_card_labels[1].show()
        self.camera_card_labels[1].setFg(CREAM if local else MINT)
        self.preview_images[1].show() if local and self.camera_enabled and self.menu_mode == "camera" else self.preview_images[1].hide()
        self._show_button(self.shared_button, local)

        if self.camera_enabled:
            raw_status = self.camera_hub.camera_status(0).lower()
            if any(token in raw_status for token in ("mediapipe", "opencv", "importerror", "no module", "cannot import")):
                camera_message = "Śledzenie niedostępne · możesz użyć klawiatury."
            elif "sylwetki" in raw_status:
                camera_message = "Kamera działa · stań w kadrze, aby uruchomić śledzenie."
            elif "oczekiwanie" in raw_status or "uruchamianie" in raw_status:
                camera_message = "Uruchamiam kamerę i analizę ruchu."
            else:
                camera_message = "Śledzenie działa · wykonaj zamach."
            short_status = camera_message
        else:
            camera_message = "Kamera wyłączona. Klawiatura pozostaje dostępna."
            short_status = "KAMERA WYŁĄCZONA  ·  KLAWIATURA DOSTĘPNA"
        self.home_status.setText(short_status.upper())
        layout = self.camera_hub.layout
        if layout == "dual":
            layout_text = (f"Dwie kamery: gracz 1 → kamera {self.settings['camera_1']}, "
                           f"gracz 2 → kamera {self.settings['camera_2']}.")
        elif layout == "shared":
            layout_text = "Wspólna kamera: lewa połowa podglądu to gracz 1, prawa to gracz 2."
        else:
            layout_text = ""
        self.menu_status.setText(f"{self.camera_hub.scan_status}  ·  {camera_message}" + (f"\n{layout_text}" if layout_text else ""))
        self.motion_badge.setText("KAMERA AKTYWNA" if self.camera_enabled else "TRYB RUCHOWY")
        if self.game_started:
            main_line, sub_line = score_lines(self.match, self.settings["mode"] == "local")
            self.pause_score.setText(main_line.replace("● ", "").replace(" ●", "") + "\n" + sub_line)
        else:
            self.pause_score.setText("MECZ NIEZAKOŃCZONY")

        if self.calibration_player is not None or self.calibration_finished:
            player = self.calibration_player if self.calibration_player is not None else self.calibration_completed_player
            self.calibration_heading.setText(f"KALIBRACJA  ·  GRACZ {player + 1}")
            if self.calibration_finished:
                active_step = 4
                self.calibration_instruction.setText("Kalibracja zakończona. Możesz rozpocząć mecz.")
                self.calibration_progress.setText("Gotowe · wszystkie trzy zamachy zostały zapisane.")
                self._set_button(self.calibration_cancel_button, "GOTOWE", YELLOW, INK)
            else:
                active_step = max(0, min(self.calibration_step, 3))
                instructions = (
                    "Stań w kadrze i utrzymaj pozycję gotowości przez chwilę.",
                    "Forehand: ręka po swojej stronie, przytrzymaj, szybko przed tułowiem.",
                    "Backhand: ręka po drugiej stronie, przytrzymaj, zamach przez tułów.",
                    "Serwis: ręka nad głową, przytrzymaj, szybko w dół i do przodu.",
                )
                sample = self._tracking_sample(self.calibration_player) if self.calibration_player is not None else None
                if sample is not None and sample.phase in ("przygotowanie", "uzbrojony", "odrzucony", "ramie"):
                    live = phase_text(sample)
                else:
                    live = ""
                if self.calibration_message.startswith("Oczekuję"):
                    self.calibration_instruction.setText(self.calibration_message)
                else:
                    self.calibration_instruction.setText(instructions[active_step])
                progress = f"KROK {max(1, active_step)} Z 3  ·  {self.calibration_message.upper()}"
                self.calibration_progress.setText(progress + (f"\nKAMERA: {live}" if live else ""))
                self._set_button(self.calibration_cancel_button, "ANULUJ KALIBRACJĘ", YELLOW, INK)
            for index, item in enumerate(self.calibration_steps):
                completed = self.calibration_finished or index < active_step
                selected = self.calibration_finished or index == active_step
                fill = YELLOW if selected else TEAL if completed else DEEP
                text_fill = INK if selected else CREAM if completed else MINT
                self._set_button(item, fill=fill, text_fill=text_fill)
            if self.menu_mode == "camera":
                self.calibration_overlay.show()
        else:
            self.calibration_overlay.hide()

        if self.in_menu:
            self.menu_frame.show()

    def _save(self):
        try:
            save_settings(self.settings)
        except OSError as exc:
            self.menu_status.setText(f"Nie można zapisać ustawień: {exc}")

    def _start_game(self):
        self.calibration_player = None
        self.calibration_finished = False
        self.match = self._new_match()
        self._reset_tutorial()
        self.visual_event_seen = 0
        self.game_started = True
        self.results_visible = False
        self.in_menu = False
        self.menu_mode = None
        self.menu_frame.hide()
        self.hud_frame.show()
        self.hud_feedback_panel.show()
        self.message_label.show()
        for image in self.preview_images:
            image.hide()
        for label in self.preview_labels:
            label.hide()
        self.last_sample_times = [0.0, 0.0]
        self.swing_seen = [
            sample.swing_id if (sample := self.camera_hub.latest_for_player(player)) is not None else 0
            for player in range(2)
        ]
        self.auto_centers = [None, None]
        self.auto_vertical_centers = [None, None]

    def _return_to_game(self):
        if self.game_started and not self.results_visible:
            self.in_menu = False
            self.menu_mode = None
            self.menu_frame.hide()
            self.hud_frame.show()
            for image in self.preview_images:
                image.hide()
            for label in self.preview_labels:
                label.hide()

    def _toggle_menu(self):
        if self.results_visible:
            return
        if self.in_menu:
            if self.calibration_player is not None or self.calibration_finished:
                self._cancel_calibration()
            elif self.menu_mode == "camera":
                self._close_camera_setup()
            elif self.menu_mode == "pause":
                self._return_to_game()
        elif self.game_started:
            self.menu_return_mode = "pause"
            self._show_menu_screen("pause")
            self.hud_frame.hide()

    def _reset_match(self):
        if self.game_started:
            if self.results_visible:
                self._replay_match()
                return
            self.match = self._new_match()
            self._reset_tutorial()
            self.visual_event_seen = 0

    def _open_camera_setup(self):
        self.menu_return_mode = "pause" if self.game_started else "home"
        self._show_menu_screen("camera")
        self.hud_frame.hide()
        self._sync_menu()

    def _close_camera_setup(self):
        if self.calibration_player is not None or self.calibration_finished:
            self.calibration_player = None
            self.calibration_finished = False
            self.calibration_overlay.hide()
        destination = self.menu_return_mode if self.menu_return_mode in ("home", "pause") else "home"
        self._show_menu_screen(destination)
        if destination == "home":
            self.hud_frame.hide()
        self._sync_menu()

    def _cancel_calibration(self):
        self.calibration_player = None
        self.calibration_finished = False
        self.calibration_message = "Kalibracja anulowana."
        self.calibration_overlay.hide()
        self._sync_menu()

    def _go_home(self):
        self.game_started = False
        self.results_visible = False
        self.tutorial_active = False
        self.tutorial_complete = False
        self.visual_event_seen = 0
        self.calibration_player = None
        self.calibration_finished = False
        self.menu_return_mode = "home"
        self.hud_frame.hide()
        self._show_menu_screen("home")
        self._sync_menu()

    def _restart_from_pause(self):
        self.match = self._new_match()
        self._reset_tutorial()
        self.visual_event_seen = 0
        self.results_visible = False
        self.game_started = True
        self._return_to_game()

    def _replay_match(self):
        self.match = self._new_match()
        self._reset_tutorial()
        self.visual_event_seen = 0
        self.results_visible = False
        self.game_started = True
        self._return_to_game()

    def _show_results(self):
        winner = self.match.score.match_winner
        if winner is None or self.settings["mode"] in ("training", "tutorial"):
            return
        self.results_visible = True
        if self.settings["mode"] == "ai":
            won = winner == 0
            self.result_heading.setText("MECZ WYGRANY" if won else "MECZ PRZEGRANY")
            self.result_subtitle.setText("Twój zamach rozstrzygnął spotkanie." if won else "AI zdobyło dwa sety. Zagraj o rewanż.")
        else:
            self.result_heading.setText(f"WYGRYWA GRACZ {winner + 1}")
            self.result_subtitle.setText("Dobra gra. Możecie od razu zagrać rewanż.")
        sets = self.match.score.set_history
        self.result_score.setText("     ".join(f"{a} : {b}" for a, b in sets) or "2 : 0")
        self._show_menu_screen("results")
        self.hud_frame.hide()

    def _toggle_hand(self, player: int):
        if player == 1 and self.settings["mode"] != "local":
            return
        self.settings["dominant_hand"][player] = "lewa" if self.settings["dominant_hand"][player] == "prawa" else "prawa"
        self._save()
        # Nowa ręka trafia do detektora bez restartu kamery.
        self.camera_hub.set_hands(self.settings["dominant_hand"])
        self.match.hands = list(self.settings["dominant_hand"])
        self.scene.set_hands(self.settings["dominant_hand"])
        self.menu_status.setText(f"Gracz {player + 1}: ręka dominująca {self.settings['dominant_hand'][player]}.")
        self._sync_menu()

    def _keyboard_swing(self, player: int):
        if not self.game_started or self.in_menu:
            return
        if player == 1 and self.settings["mode"] != "local":
            return
        direction = float(self.key_state["right"] or self.key_state["p2_right"]) - float(self.key_state["left"] or self.key_state["p2_left"])
        self.last_swing_events[player] = {"type": "manual", "speed": 2.9, "direction": direction, "time": self.match.time}

    def _enter_action(self):
        if self.in_menu:
            if self.menu_mode == "camera":
                self._close_camera_setup()
            elif self.menu_mode == "results":
                self._replay_match()
            elif self.menu_mode == "pause":
                self._return_to_game()
            else:
                self._start_game()
            return
        self._keyboard_swing(1)

    def _demo_point(self, winner: int):
        if self.game_started:
            self.match.grant_demo_point(winner)

    def _collect_camera_inputs(self):
        events: dict[int, dict] = {}
        if not self.camera_startup_checked and self.camera_hub.scan_status.startswith("Kamery:"):
            self.camera_startup_checked = True
            detected = self.camera_hub.detected_cameras
            if detected:
                if self.settings["camera_1"] not in detected:
                    self.settings["camera_1"] = detected[0]
                if self.settings["camera_2"] not in detected:
                    others = [index for index in detected if index != self.settings["camera_1"]]
                    self.settings["camera_2"] = others[0] if others else detected[0]
                self._save()
                # Sterowanie ruchem jest głównym wejściem: pierwsza dostępna kamera
                # startuje automatycznie, a menu nadal pozwala ją zatrzymać.
                self._restart_cameras()
        for player in range(2):
            sample = self.camera_hub.latest_for_player(player) if self.camera_enabled else None
            if sample is not None:
                self.latest_samples[player] = sample
                self.last_sample_times[player] = sample.timestamp
                if self.swing_seen[player] < 0:
                    self.swing_seen[player] = sample.swing_id
                elif sample.swing_id > self.swing_seen[player]:
                    self.swing_seen[player] = sample.swing_id
                    event_type = sample.swing_type
                    raw_speed = sample.swing_speed
                    raw_reach = sample.swing_reach
                    calibration = self.settings["calibration"][player]
                    calibrated_speed = calibration.get("swing_speed", {}).get(event_type, 0.0)
                    if self.calibration_player != player and calibrated_speed > 0.0:
                        speed = max(0.0, min(5.0, raw_speed * 2.5 / calibrated_speed))
                    else:
                        speed = raw_speed
                    calibrated_reach = calibration.get("swing_reach", {}).get(event_type, 0.0)
                    reach = max(0.8, min(1.2, raw_reach / calibrated_reach)) if calibrated_reach > 0 else 1.0
                    events[player] = {
                        "type": event_type,
                        "speed": speed,
                        "raw_speed": raw_speed,
                        "reach": reach,
                        "raw_reach": raw_reach,
                        "direction": sample.swing_direction,
                        "confidence": sample.swing_confidence,
                        "time": sample.timestamp,
                        "source": "camera",
                    }
                self._update_calibration(player, sample, events.get(player))
        if self.in_menu:
            self._sync_menu()
        return events

    def _body_controls(self):
        horizontal = [0.0, 0.0]
        vertical = [0.0, 0.0]
        now = time.monotonic()
        for player in range(2):
            sample = self.latest_samples.get(player)
            if not self.camera_enabled or sample is None or now - sample.timestamp > 0.72:
                if self.camera_enabled and now - self.last_sample_times[player] > 0.72:
                    self.latest_samples.pop(player, None)
                continue
            calibration = self.settings["calibration"][player]
            center = calibration.get("center_x")
            if center is None:
                if self.auto_centers[player] is None:
                    self.auto_centers[player] = sample.center_x
                center = self.auto_centers[player]
            center_y = calibration.get("center_y")
            if center_y is None:
                if self.auto_vertical_centers[player] is None:
                    self.auto_vertical_centers[player] = sample.center_y
                center_y = self.auto_vertical_centers[player]
            reference_torso = calibration.get("torso_height", sample.torso_height)
            body_scale = max(0.65, min(1.45, reference_torso / max(0.12, sample.torso_height)))
            if self.settings["movement_control"] == "lean":
                points = sample.landmarks
                required = ("left_shoulder", "right_shoulder", "left_hip", "right_hip")
                if all(name in points for name in required):
                    shoulder_x = (points["left_shoulder"][0] + points["right_shoulder"][0]) * 0.5
                    hip_x = (points["left_hip"][0] + points["right_hip"][0]) * 0.5
                    lean = (shoulder_x - hip_x) / max(0.12, sample.torso_height)
                    lean = 0.0 if abs(lean) < 0.08 else math.copysign(min(1.0, (abs(lean) - 0.08) / 0.34), lean)
                    if self.settings["mode"] == "local" and player == 1:
                        lean = -lean
                    horizontal[player] = lean * 5.0
                else:
                    horizontal[player] = 0.0
            else:
                horizontal[player] = max(-5.0, min(5.0, (sample.center_x - center) * 18.0 * body_scale))
            vertical[player] = max(-1.0, min(1.0, -(sample.center_y - center_y) * 5.0))
        self.camera_movement = horizontal.copy()
        # Klawiatura sumuje się z ruchem kamery i pozostaje też ścieżką awaryjną.
        horizontal[0] = max(-5.0, min(5.0, horizontal[0] + float(self.key_state["right"]) - float(self.key_state["left"])))
        horizontal[1] = max(-5.0, min(5.0, horizontal[1] + float(self.key_state["p2_right"]) - float(self.key_state["p2_left"])))
        vertical[0] = max(-1.0, min(1.0, vertical[0] + float(self.key_state["forward"]) - float(self.key_state["back"])))
        vertical[1] = max(-1.0, min(1.0, vertical[1] + float(self.key_state["p2_back"]) - float(self.key_state["p2_forward"])))
        return horizontal, vertical

    def _update_tutorial(self, dt: float, swings: dict[int, dict]) -> None:
        if not self.tutorial_active:
            return
        sample = self._tracking_sample(0)
        hand = "right" if self.settings["dominant_hand"][0] == "prawa" else "left"
        if not self.camera_enabled:
            self.tutorial_status_text = "KAMERA WYŁĄCZONA · ESC → USTAWIENIA KAMERY"
            self.tutorial_progress = 0.0
            return
        if sample is None:
            self.tutorial_status_text = "NIE WIDZĘ SYLWETKI · STAŃ PRZODEM DO KAMERY"
            self.tutorial_progress = 0.0
            return
        if self.tutorial_step == 0:
            joints = {
                "BARKI": ("left_shoulder", "right_shoulder"),
                "BIODRA": ("left_hip", "right_hip"),
                "ŁOKIEĆ": (f"{hand}_elbow",),
                "NADGARSTEK": (f"{hand}_wrist",),
            }
            missing = [label for label, names in joints.items()
                       if min(sample.visibility.get(name, 0.0) for name in names) < 0.5]
            in_frame = not missing and 0.08 <= sample.center_x <= 0.92
            self.tutorial_progress = min(1.0, self.tutorial_progress + dt / 1.2) if in_frame else 0.0
            self.tutorial_status_text = "WIDOCZNE: BARKI · BIODRA · ŁOKIEĆ · NADGARSTEK" if not missing else "NIE WIDAĆ: " + " · ".join(missing)
            if self.tutorial_progress >= 1.0:
                self._advance_tutorial()
        elif self.tutorial_step == 1:
            movement = self.camera_movement[0]
            for side, active in (("left", movement < -1.2), ("right", movement > 1.2)):
                self.tutorial_move_hold[side] = self.tutorial_move_hold[side] + dt if active else 0.0
                if self.tutorial_move_hold[side] >= 0.25:
                    self.tutorial_sides_seen.add(side)
            left = "OK" if "left" in self.tutorial_sides_seen else "—"
            right = "OK" if "right" in self.tutorial_sides_seen else "—"
            self.tutorial_status_text = f"W LEWO: {left}   ·   W PRAWO: {right}"
            self.tutorial_progress = len(self.tutorial_sides_seen) / 2.0
            if self.tutorial_sides_seen == {"left", "right"}:
                self._advance_tutorial()
        elif self.tutorial_step == 2:
            if sample.phase == "uzbrojony":
                self.tutorial_progress = min(1.0, self.tutorial_progress + dt / 0.25)
            elif sample.phase == "przygotowanie":
                self.tutorial_progress = 0.6 * sample.hold_progress
            else:
                self.tutorial_progress = 0.0
            self.tutorial_status_text = phase_text(sample)
            if self.tutorial_progress >= 1.0:
                self._advance_tutorial()
        else:
            expected = {3: "forehand", 4: "backhand", 5: "serwis"}[self.tutorial_step]
            event = swings.get(0)
            if event and event.get("source") == "camera":
                if event.get("type") == expected:
                    self.tutorial_reps += 1
                    if self.tutorial_reps >= self.TUTORIAL_REPS:
                        self._advance_tutorial()
                        return
                    self._tutorial_say(f"Dobrze! {self.tutorial_reps}/{self.TUTORIAL_REPS} · jeszcze raz.", 1.8)
                else:
                    names = {"forehand": "forehand", "backhand": "backhand", "serwis": "serwis"}
                    self._tutorial_say(f"Wykryto {names.get(event.get('type'), 'inny ruch')} · ćwiczymy {expected}.", 2.4)
            elif sample.reject_reason:
                self._tutorial_say(reject_text(sample.reject_reason), 1.4)
            self.tutorial_progress = self.tutorial_reps / self.TUTORIAL_REPS
            self.tutorial_status_text = f"POWTÓRZENIA {self.tutorial_reps}/{self.TUTORIAL_REPS}  ·  {phase_text(sample)}"

    def _sample_reach(self, player: int, sample: PoseSample) -> float:
        hand_side = "right" if self.settings["dominant_hand"][player] == "prawa" else "left"
        wrist = sample.landmarks.get(f"{hand_side}_wrist")
        shoulder = sample.landmarks.get(f"{hand_side}_shoulder")
        if wrist is None or shoulder is None:
            return 1.0
        return math.hypot(wrist[0] - shoulder[0], wrist[1] - shoulder[1]) / max(0.12, sample.torso_height)

    def _position_hud_camera(self, index: int, center_x: float) -> None:
        """Zachowane dla zgodności; podglądy mają teraz stałe miejsca w HUD."""
        return None

    def _update_preview(self):
        camera_screen_active = self.in_menu and self.menu_mode == "camera"
        hud_active = self.game_started and not self.in_menu
        local = self.settings["mode"] == "local"
        layout = self.camera_hub.layout if self.camera_enabled else "off"
        # Przy wspólnej kamerze w HUD wystarczy jeden podgląd z oboma graczami.
        hud_count = 1 if (not local or layout == "shared") else 2
        for index, preview in enumerate(self.hud_previews):
            show = hud_active and index < hud_count
            preview["node"].show() if show else preview["node"].hide()
        if not camera_screen_active and not hud_active:
            return

        for index in range(2):
            active = index == 0 or local
            snapshot = self.camera_hub.snapshot_for_player(index) if (self.camera_enabled and active) else None
            sample = self.camera_hub.latest_for_player(index) if snapshot is not None else None
            has_image = False
            try:
                has_image = self._upload_preview(index, snapshot)
            except Exception as exc:
                if camera_screen_active:
                    self.menu_status.setText(f"Podgląd kamery niedostępny: {exc}")
            if not active:
                placeholder = "DOSTĘPNY W\nTRYBIE 2 GRACZY"
            elif not self.camera_enabled:
                placeholder = f"KAMERA {index + 1}\nWŁĄCZ ŚLEDZENIE"
            elif snapshot is not None and snapshot.error:
                placeholder = snapshot.error.upper()
            else:
                placeholder = f"KAMERA {index + 1}\nURUCHAMIANIE…"
            phase = phase_text(sample) if sample is not None else ("STAŃ W KADRZE" if has_image else "")

            if camera_screen_active:
                image = self.preview_images[index]
                label = self.preview_labels[index]
                if has_image:
                    self._set_preview_texture(image, self.preview_textures[index], 14)
                    image.show()
                    label.hide()
                else:
                    image.hide()
                    label.setText(placeholder)
                    label.show()
                self.preview_phase_labels[index].setText(phase if active else "")
            if hud_active and index < hud_count:
                preview = self.hud_previews[index]
                preview["title"].setText(self._camera_title(index)[:26])
                if has_image:
                    self._set_preview_texture(preview["image"], self.preview_textures[index], 33)
                    preview["image"].show()
                    preview["placeholder"].hide()
                else:
                    preview["image"].hide()
                    preview["placeholder"].setText(placeholder if self.camera_enabled else "KAMERA WYŁĄCZONA\nKLAWIATURA DZIAŁA")
                    preview["placeholder"].show()
                if layout == "shared":
                    texts = [phase_text(self.camera_hub.latest_for_player(p), short=True).split(" · ")[0] for p in range(2)]
                    preview["phase"].setText(f"G1 {texts[0]}  ·  G2 {texts[1]}"[:34])
                else:
                    short = phase_text(sample, short=True) if sample is not None else phase
                    preview["phase"].setText(short[:32])

    def _update(self, task):
        current = ClockObject.getGlobalClock().getFrameTime()
        dt = min(0.05, max(0.0, current - self.last_clock))
        self.last_clock = current
        swings = self._collect_camera_inputs()
        if not self.in_menu and self.game_started:
            swings.update(self.last_swing_events)
            self.last_swing_events = {}
            movement, depth = self._body_controls()
            self._update_tutorial(dt, swings)
            if self.tutorial_active:
                # Podczas lekcji zamachy animują postać, ale nie uruchamiają piłek.
                for player, event in swings.items():
                    self.match.swing_anim[player] = (event.get("type", "forehand") if event.get("type") != "manual" else "forehand", self.match.time)
                swings = {}
            self.match.update(dt, movement, swings, current, depth)
            if self.match.phase == "finished" and not self.results_visible:
                self._show_results()
            event = self.match.visual_event
            if event is not None and event[0] > self.visual_event_seen:
                self.visual_event_seen = event[0]
                colors = {
                    "hit": (0.28, 0.96, 0.72, 1),
                    "miss": (1.0, 0.31, 0.23, 1),
                    "let": (0.98, 0.77, 0.30, 1),
                    "point": (1.0, 0.84, 0.35, 1),
                    "win": (0.78, 0.75, 1.0, 1),
                    "bounce": (1.0, 0.96, 0.85, 1),
                }
                size = 0.8 if event[1] in ("point", "win") else 0.42
                self.scene.flash(event[2], colors.get(event[1], colors["hit"]), size, kind=event[1])
            self.scene.match_time = self.match.time
            ball_visible = not self.tutorial_active
            self.scene.update(
                self.match.ball,
                self.match.positions,
                self.match.depths,
                self.match.racket_angles,
                self.match.target_marker,
                swings=self.match.swing_anim,
                prepared=[self._prepared_kind(0), self._prepared_kind(1) if self.settings["mode"] == "local" else ""],
                ball_visible=ball_visible,
            )
        self._update_preview()
        self._update_hud()
        return task.cont

    def _update_hud(self):
        if not self.game_started:
            return
        local = self.settings["mode"] == "local"
        if self.tutorial_active:
            title, instruction = self.TUTORIAL_STEPS[self.tutorial_step]
            self.score_label.setText(f"SAMOUCZEK  ·  {self.tutorial_step + 1} / {len(self.TUTORIAL_STEPS)}")
            self.score_sub_label.setText(title)
            self.tutorial_card.show()
            self.hud_feedback_panel.hide()
            self.message_label.hide()
            self.tutorial_title.setText(f"{self.tutorial_step + 1}. {title}")
            self.tutorial_text.setText(textwrap.fill(instruction, width=36, break_long_words=False))
            progress = max(0.0, min(1.0, self.tutorial_progress))
            left_x = 168 - 132
            width = 264 * progress
            if progress <= 0.01:
                self.tutorial_bar.hide()
            else:
                self.tutorial_bar.show()
                self.tutorial_bar.setSx(progress)
                bx, bz = self._pixel_pos(left_x + width / 2, 578)
                self.tutorial_bar.setX(bx)
            self.tutorial_status.setText(textwrap.fill(self.tutorial_status_text, width=38, break_long_words=False))
            feedback = self.tutorial_feedback if time.monotonic() < self.tutorial_feedback_until else ""
            self.tutorial_feedback_label.setText(textwrap.fill(feedback.upper(), width=34, break_long_words=False))
        else:
            self.tutorial_card.hide()
            if self.tutorial_complete and self.match.phase == "training_wait" and not self.match.message:
                self.match.message = "Samouczek ukończony. Odbijaj piłki podawane przez maszynę."
            main_line, sub_line = score_lines(self.match, local)
            self.score_label.setText(main_line)
            self.score_sub_label.setText(sub_line)
            message = self.match.message if not self.results_visible else ""
            wrapped = textwrap.fill(message.upper(), width=28, break_long_words=False)
            self.message_label.setText(wrapped)
            line_count = len(wrapped.splitlines()) or 1
            mx, mz = self._pixel_pos(162, 657 - (line_count - 1) * 9.5)
            self.message_label.setPos(mx, mz)
            if message:
                lowered = message.lower()
                if "czysto!" in lowered or "w grze" in lowered or "dobre odbicie" in lowered or "dobry serwis" in lowered:
                    self.hud_feedback_panel.setColor(*TEAL)
                    self.message_label.setFg(CREAM)
                elif any(token in lowered for token in ("słabo", "za późno", "aut", "nie trafiła", "za wcześnie",
                                                        "pudło", "za daleko", "siatka", "błąd", "za lekki", "za słaby")):
                    self.hud_feedback_panel.setColor(*CORAL)
                    self.message_label.setFg(INK)
                else:
                    self.hud_feedback_panel.setColor(*YELLOW)
                    self.message_label.setFg(INK)
                self.hud_feedback_panel.show()
                self.message_label.show()
            else:
                self.hud_feedback_panel.hide()
                self.message_label.hide()
        status = camera_status_text(self.camera_enabled, self.camera_hub, local)
        self.status_label.setText(status.upper())
        tracking = any(self._tracking_sample(p) is not None for p in range(2 if local else 1))
        self.status_dot.setColor(*((0.43, 0.87, 0.36, 1) if tracking else CORAL))

    def _tutorial_say(self, text: str, seconds: float = 2.2):
        self.tutorial_feedback = text
        self.tutorial_feedback_until = time.monotonic() + seconds

    def _toggle_rotate_camera(self):
        self.settings["rotate_camera_180"] = not self.settings["rotate_camera_180"]
        self._save()
        if self.camera_enabled:
            self._restart_cameras()
        self._sync_menu()

    def _tracking_sample(self, player: int = 0):
        sample = self.latest_samples.get(player)
        if not self.camera_enabled or sample is None or time.monotonic() - sample.timestamp > 0.6:
            return None
        return sample

    def _prepared_kind(self, player: int) -> str:
        sample = self._tracking_sample(player)
        if sample is None or sample.phase not in ("przygotowanie", "uzbrojony"):
            return ""
        return sample.prepared

    def _upload_preview(self, index: int, snapshot) -> bool:
        """Wysyła klatkę do tekstury. Panda3D oczekuje BGR i wierszy od dołu."""
        if snapshot is None or snapshot.image is None:
            return False
        texture = self.preview_textures[index]
        key = (snapshot.camera_id, snapshot.frame_id)
        if self.preview_frame_ids[index] == key:
            return True
        import cv2

        frame = snapshot.image
        height, width = frame.shape[:2]
        if texture.getXSize() != width or texture.getYSize() != height:
            texture.setup2dTexture(width, height, Texture.T_unsigned_byte, Texture.F_rgb8)
        texture.setRamImage(cv2.flip(frame, 0).tobytes())
        self.preview_frame_ids[index] = key
        return True

    @staticmethod
    def _set_preview_texture(image, texture, layer: int) -> None:
        """Podpina teksturę podglądu raz; setImage odtwarza węzeł i gubi warstwę."""
        if image.getTexture() != texture:
            image.setImage(texture)
        image.setBin("fixed", layer)

    def _camera_title(self, index: int) -> str:
        layout = self.camera_hub.layout
        camera_id = self.settings["camera_1"] if index == 0 or layout == "shared" else self.settings["camera_2"]
        name = self.camera_hub.camera_names.get(camera_id) or f"KAMERA {camera_id}"
        if layout == "shared":
            return f"WSPÓLNA · {name}".upper()
        return f"GRACZ {index + 1} · {name}".upper()

    def userExit(self):
        self.camera_hub.stop()
        super().userExit()


def main():
    try:
        app = AITennisApp()
        app.run()
    except Exception as exc:
        print("Gra nie mogła się uruchomić.")
        print(f"{type(exc).__name__}: {exc}")
        print("Sprawdź sterownik grafiki, instalację Panda3D oraz README.md.")
        raise


if __name__ == "__main__":
    main()
