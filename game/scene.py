"""Czytelna scena kortu 3D z modelami wykonanymi z geometrii Panda3D."""

from __future__ import annotations

import math
from pathlib import Path

from panda3d.core import (
    AmbientLight,
    CardMaker,
    ClockObject,
    DirectionalLight,
    Filename,
    LineSegs,
    Point3,
    Texture,
    TextureStage,
    Vec3,
)


class TennisScene:
    COURT_HALF_WIDTH = 5.48
    COURT_HALF_LENGTH = 10.97

    def __init__(self, base):
        self.base = base
        self.root = base.render.attachNewNode("court-scene")
        self.texture_dir = Path(__file__).resolve().parent / "assets" / "textures"
        self.court_texture = self._load_tiled_texture("court-surface.png")
        self.apron_texture = self._load_tiled_texture("court-apron.png")
        self.ball_texture = self._load_tiled_texture("tennis-ball-felt.png")
        self.shorts_texture = self._load_tiled_texture("player-shorts.png")
        self.racket_grip_texture = self._load_tiled_texture("racket-overgrip.png")
        self.audience_texture = self._load_tiled_texture("audience-stands.png")
        self.player_textures = [
            self._load_tiled_texture("player-teal-jersey.png"),
            self._load_tiled_texture("player-coral-jersey.png"),
        ]
        self.player_legs = [[], []]
        self.player_arm_rigs = [[], []]
        self.player_last_positions = [None, None]
        self.player_stride_phase = [0.0, 0.0]
        self.player_nodes = [self._make_player(0), self._make_player(1)]
        self.rackets = [self._make_racket(i) for i in range(2)]
        self.ball = self._sphere("ball", (1, 1, 1, 1), 0.19)
        if self.ball_texture is not None:
            self.ball.setTexture(TextureStage.getDefault(), self.ball_texture, 1)
            self.ball.setTexScale(TextureStage.getDefault(), 3, 3)
        self.ball.reparentTo(self.root)
        self.ball.setPos(0, 0, 1)
        self.target_marker = self._make_marker()
        self.target_marker.hide()
        self.hit_flash: tuple[float, int] | None = None
        self._build_court()
        self._build_stands()
        self._set_lighting()
        self._set_camera()
        self.update((0.0, -8.8, 2.2), [0.0, 0.0], [-8.9, 8.9], [0.0, 0.0], None)

    def _load_tiled_texture(self, filename: str):
        path = self.texture_dir / filename
        if not path.exists():
            return None
        texture = self.base.loader.loadTexture(Filename.fromOsSpecific(str(path)))
        if texture is not None:
            texture.setWrapU(Texture.WM_repeat)
            texture.setWrapV(Texture.WM_repeat)
            texture.setMinfilter(Texture.FT_linear_mipmap_linear)
            texture.setMagfilter(Texture.FT_linear)
        return texture

    def _sphere(self, name: str, color, scale):
        node = self.base.loader.loadModel("models/misc/sphere")
        node.setName(name)
        node.setScale(scale)
        node.setColor(*color)
        node.setTwoSided(True)
        return node

    def _make_player(self, player: int):
        colors = ((0.12, 0.77, 0.74, 1), (0.97, 0.42, 0.22, 1))
        accents = ((0.92, 0.88, 0.71, 1), (0.97, 0.78, 0.40, 1))
        skin = ((0.76, 0.48, 0.32, 1), (0.88, 0.63, 0.48, 1))[player]
        dark = (0.045, 0.075, 0.095, 1)
        node = self.root.attachNewNode(f"player-{player + 1}")

        pelvis = self._sphere("shorts", dark, (0.32, 0.24, 0.25))
        pelvis.reparentTo(node)
        pelvis.setPos(0, 0, 0.88)
        if self.shorts_texture is not None:
            pelvis.setTexture(TextureStage.getDefault(), self.shorts_texture, 1)
            pelvis.setTexScale(TextureStage.getDefault(), 1, 1.5)
            pelvis.setColor(1, 1, 1, 1)
        waistband = self._sphere("shorts-waistband", accents[player], (0.31, 0.235, 0.055))
        waistband.reparentTo(node)
        waistband.setPos(0, 0, 1.04)

        torso = self._sphere("torso", colors[player], (0.36, 0.245, 0.53))
        torso.reparentTo(node)
        torso.setPos(0, 0, 1.45)
        jersey = self.player_textures[player]
        if jersey is not None:
            torso.setTexture(TextureStage.getDefault(), jersey, 1)
            torso.setColor(1, 1, 1, 1)

        collar = self._sphere("jersey-collar", accents[player], (0.16, 0.20, 0.065))
        collar.reparentTo(node)
        collar.setPos(0, 0, 1.88)
        neck = self._sphere("neck", skin, (0.105, 0.11, 0.15))
        neck.reparentTo(node)
        neck.setPos(0, 0, 1.93)
        head = self._sphere("head", skin, (0.225, 0.205, 0.265))
        head.reparentTo(node)
        head.setPos(0, 0, 2.12)
        hair = self._sphere("hair", dark, (0.225, 0.205, 0.12))
        hair.reparentTo(node)
        hair.setPos(0, 0, 2.30)
        headband = self._sphere("headband", accents[player], (0.228, 0.211, 0.045))
        headband.reparentTo(node)
        headband.setPos(0, 0, 2.21)
        for eye_x in (-0.07, 0.07):
            eye = self._sphere("eye", dark, (0.022, 0.018, 0.025))
            eye.reparentTo(node)
            eye.setPos(eye_x, 0.191, 2.14)

        for leg_side in (-1, 1):
            hip = node.attachNewNode("leg-hip-pivot")
            hip.setPos(leg_side * 0.16, 0, 0.92)
            thigh = self._sphere("shorts-leg", dark, (0.145, 0.16, 0.30))
            thigh.reparentTo(hip)
            thigh.setPos(0, 0, -0.24)
            if self.shorts_texture is not None:
                thigh.setTexture(TextureStage.getDefault(), self.shorts_texture, 1)
                thigh.setColor(1, 1, 1, 1)
            knee = hip.attachNewNode("leg-knee-pivot")
            knee.setPos(0, 0, -0.48)
            calf = self._sphere("calf", skin, (0.105, 0.115, 0.21))
            calf.reparentTo(knee)
            calf.setPos(0, 0, -0.18)
            sock = self._sphere("sock", accents[player], (0.11, 0.12, 0.085))
            sock.reparentTo(knee)
            sock.setPos(0, 0, -0.35)
            shoe = self._sphere("shoe", dark, (0.14, 0.21, 0.085))
            shoe.reparentTo(knee)
            shoe.setPos(0, 0.045, -0.36)
            sole = self._sphere("shoe-sole", accents[player], (0.14, 0.205, 0.025))
            sole.reparentTo(knee)
            sole.setPos(0, 0.045, -0.425)
            self.player_legs[player].append((hip, knee))

        for arm_side in (-1, 1):
            shoulder_pivot = node.attachNewNode("arm-shoulder-pivot")
            shoulder_pivot.setPos(arm_side * 0.29, 0, 1.70)
            upper_arm = self._sphere("upper-arm", colors[player], (0.135, 0.145, 0.29))
            upper_arm.reparentTo(shoulder_pivot)
            upper_arm.setPos(arm_side * 0.075, 0, -0.13)
            if jersey is not None:
                upper_arm.setTexture(TextureStage.getDefault(), jersey, 1)
                upper_arm.setColor(1, 1, 1, 1)
            elbow_pivot = shoulder_pivot.attachNewNode("arm-elbow-pivot")
            elbow_pivot.setPos(arm_side * 0.14, 0, -0.29)
            forearm = self._sphere("forearm", skin, (0.092, 0.105, 0.23))
            forearm.reparentTo(elbow_pivot)
            forearm.setPos(arm_side * 0.025, 0, -0.13)
            wristband = self._sphere("wristband", accents[player], (0.102, 0.112, 0.045))
            wristband.reparentTo(elbow_pivot)
            wristband.setPos(arm_side * 0.025, 0, -0.25)
            hand_part = self._sphere("hand", skin, (0.092, 0.08, 0.105))
            hand_part.reparentTo(elbow_pivot)
            hand_part.setPos(arm_side * 0.025, 0, -0.31)
            self.player_arm_rigs[player].append((shoulder_pivot, elbow_pivot, arm_side))
        return node

    def _make_racket(self, player: int):
        lines = LineSegs(f"racket-{player + 1}")
        lines.setThickness(3.2)
        lines.setColor(0.83, 0.95, 0.88, 1)
        radius_x, radius_z = 0.27, 0.38
        steps = 26
        for i in range(steps + 1):
            angle = 2 * math.pi * i / steps
            point = Point3(math.cos(angle) * radius_x, 0, math.sin(angle) * radius_z)
            if i == 0:
                lines.moveTo(point)
            else:
                lines.drawTo(point)
        lines.setColor(0.76, 0.91, 0.83, 0.92)
        lines.setThickness(0.9)
        for i in range(-3, 4):
            z = radius_z * i / 4
            chord = radius_x * math.sqrt(max(0.0, 1.0 - (z / radius_z) ** 2))
            lines.moveTo(-chord, -0.005, z)
            lines.drawTo(chord, -0.005, z)
        for i in range(-3, 4):
            x = radius_x * i / 4
            chord = radius_z * math.sqrt(max(0.0, 1.0 - (x / radius_x) ** 2))
            lines.moveTo(x, -0.006, -chord)
            lines.drawTo(x, -0.006, chord)
        lines.setColor(0.83, 0.95, 0.88, 1)
        lines.setThickness(3.2)
        lines.moveTo(0, 0, -radius_z)
        lines.drawTo(0, 0, -0.78)
        racket = self.player_nodes[player].attachNewNode(lines.create())
        racket.setColor(0.91, 0.97, 0.88, 1)
        racket.setPos(0.52, 0.055, 1.19)
        if self.racket_grip_texture is not None:
            grip_card = CardMaker(f"racket-grip-{player + 1}")
            grip_card.setFrame(-0.045, 0.045, -0.4, 0.0)
            grip = racket.attachNewNode(grip_card.generate())
            grip.setP(90)
            grip.setY(0.012)
            grip.setTwoSided(True)
            grip.setTexture(TextureStage.getDefault(), self.racket_grip_texture, 1)
            grip.setTexScale(TextureStage.getDefault(), 1, 2)
        return racket

    def _make_marker(self):
        lines = LineSegs("player-assist-target")
        lines.setThickness(2.0)
        lines.setColor(0.26, 0.91, 0.77, 0.9)
        for i in range(49):
            angle = math.pi * 2 * i / 48
            p = Point3(math.cos(angle) * 0.58, math.sin(angle) * 0.58, 0)
            if i == 0:
                lines.moveTo(p)
            else:
                lines.drawTo(p)
        marker = self.root.attachNewNode(lines.create())
        marker.setZ(0.04)
        return marker

    def _build_court(self):
        surface = CardMaker("court-surface")
        surface.setFrame(-5.7, 5.7, -11.2, 11.2)
        court = self.root.attachNewNode(surface.generate())
        court.setP(-90)
        court.setZ(-0.01)
        court.setColor(1, 1, 1, 1)
        court.setTwoSided(True)
        if self.court_texture is not None:
            stage = TextureStage.getDefault()
            court.setTexture(stage, self.court_texture, 1)
            court.setTexScale(stage, 4, 8)

        apron = CardMaker("court-apron")
        apron.setFrame(-9.0, 9.0, -15.0, 15.0)
        floor = self.root.attachNewNode(apron.generate())
        floor.setP(-90)
        floor.setZ(-0.06)
        floor.setColor(1, 1, 1, 1) if self.apron_texture is not None else floor.setColor(0.055, 0.15, 0.17, 1)
        floor.setTwoSided(True)
        if self.apron_texture is not None:
            stage = TextureStage.getDefault()
            floor.setTexture(stage, self.apron_texture, 1)
            floor.setTexScale(stage, 6, 10)

        lines = LineSegs("court-lines")
        lines.setThickness(2.4)
        lines.setColor(0.88, 0.96, 0.91, 1)
        half = self.COURT_HALF_WIDTH
        length = self.COURT_HALF_LENGTH
        singles = 4.115
        service_y = 5.94
        self._segment(lines, -half, -length, half, -length)
        self._segment(lines, -half, length, half, length)
        self._segment(lines, -half, -length, -half, length)
        self._segment(lines, half, -length, half, length)
        self._segment(lines, -singles, -length, -singles, length)
        self._segment(lines, singles, -length, singles, length)
        for y in (-service_y, service_y):
            self._segment(lines, -singles, y, singles, y)
        self._segment(lines, 0, -service_y, 0, service_y)
        court_lines = self.root.attachNewNode(lines.create())
        court_lines.setZ(0.01)

        net_posts = LineSegs("net-posts")
        net_posts.setThickness(5)
        net_posts.setColor(0.81, 0.89, 0.86, 1)
        for x in (-5.6, 5.6):
            net_posts.moveTo(x, 0, 0)
            net_posts.drawTo(x, 0, 1.15)
        self.root.attachNewNode(net_posts.create())

        net = LineSegs("tennis-net")
        net.setThickness(2.8)
        net.setColor(0.91, 0.94, 0.91, 0.96)
        net.moveTo(-5.55, 0, 1.05)
        net.drawTo(5.55, 0, 1.05)
        net.moveTo(-5.55, 0, 0.06)
        net.drawTo(5.55, 0, 0.06)
        for i in range(23):
            x = -5.45 + i * 0.495
            net.moveTo(x, 0, 0.06)
            net.drawTo(x, 0, 1.05)
        self.root.attachNewNode(net.create())

    def _build_stands(self):
        if self.audience_texture is None:
            return
        stage = TextureStage.getDefault()
        for name, position, heading, half_length in (
            ("far-stands", (0, 14.5, 0), 0, 9.0),
            ("left-stands", (-8.7, 0, 0), 90, 12.0),
            ("right-stands", (8.7, 0, 0), 90, 12.0),
        ):
            panel = CardMaker(name)
            panel.setFrame(-half_length, half_length, 0, 4.4)
            stands = self.root.attachNewNode(panel.generate())
            stands.setH(heading)
            stands.setPos(*position)
            stands.setTwoSided(True)
            stands.setTexture(stage, self.audience_texture, 1)
            stands.setTexScale(stage, max(1.0, half_length / 2.4), 1.0)
            stands.setColor(1, 1, 1, 1)

    @staticmethod
    def _segment(lines: LineSegs, x1: float, y1: float, x2: float, y2: float) -> None:
        lines.moveTo(x1, y1, 0)
        lines.drawTo(x2, y2, 0)

    def _set_lighting(self):
        ambient = AmbientLight("ambient")
        ambient.setColor((0.70, 0.73, 0.69, 1))
        ambient_node = self.root.attachNewNode(ambient)
        self.root.setLight(ambient_node)
        sun = DirectionalLight("court-light")
        sun.setColor((0.96, 0.96, 0.88, 1))
        sun_node = self.root.attachNewNode(sun)
        sun_node.setHpr(-32, -48, 0)
        self.root.setLight(sun_node)

    def _set_camera(self):
        self.base.camLens.setFov(59)
        self.base.camLens.setNearFar(0.1, 180)
        self.base.camera.setPos(0, -27, 24)
        self.base.camera.lookAt(0, 0, 0.2)

    def update(self, ball, positions: list[float], depths: list[float], racket_angles: list[float], target_x: float | None, target_side: int = 1):
        self.ball.setPos(ball[0], ball[1], max(0.12, ball[2]))
        dt = max(0.0, min(0.05, ClockObject.getGlobalClock().getDt()))
        for i, x in enumerate(positions):
            y = depths[i]
            self.player_nodes[i].setPos(x, y, 0)
            previous = self.player_last_positions[i]
            if previous is not None and dt > 0.0:
                move_speed = math.hypot(x - previous[0], y - previous[1]) / dt
                if move_speed > 0.15:
                    self.player_stride_phase[i] += dt * min(13.0, move_speed * 1.8)
                stride = math.sin(self.player_stride_phase[i]) * min(1.0, move_speed / 2.5) * 28.0
                for leg_index, (hip, knee) in enumerate(self.player_legs[i]):
                    leg_swing = stride if leg_index == 0 else -stride
                    hip.setP(leg_swing)
                    knee.setP(max(0.0, leg_swing) * 0.62)
                for shoulder, elbow, arm_side in self.player_arm_rigs[i]:
                    racket_swing = racket_angles[i] * 0.46 if arm_side > 0 else 0.0
                    shoulder.setP(-stride * 0.34 + racket_swing)
                    elbow.setP(8.0 + max(0.0, racket_angles[i]) * (0.25 if arm_side > 0 else 0.0))
            self.player_last_positions[i] = (x, y)
            self.rackets[i].setPos(0.52, 0.055, 1.19)
            self.rackets[i].setHpr(0, 8, racket_angles[i])
            self.player_nodes[i].setH(0 if i == 0 else 180)
        if target_x is None:
            self.target_marker.hide()
        else:
            self.target_marker.show()
            self.target_marker.setPos(target_x, -8.9 if target_side == 0 else 8.9, 0.03)

    def flash(self, position, color=(0.4, 1.0, 0.8, 1), size: float = 0.45):
        pulse = self._sphere("hit-flash", color, size)
        pulse.reparentTo(self.root)
        pulse.setPos(*position)
        pulse.setTransparency(True)
        pulse.setAlphaScale(0.78)
        self.base.taskMgr.doMethodLater(0.2, lambda task: (pulse.removeNode(), task.done)[1], f"remove-hit-flash-{id(pulse)}")
