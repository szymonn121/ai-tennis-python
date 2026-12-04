"""Czytelna scena kortu 3D z modelami wykonanymi z geometrii Panda3D.

Kort ma rzeczywiste wymiary (23,77 × 10,97 m, kort singlowy 8,23 m). Linie,
siatka, trybuny i zawodnicy są budowani w kodzie; tekstury materiałów pochodzą
z ``game/assets/textures``, a siatka, naciąg i cienie są generowane lokalnie.
"""

from __future__ import annotations

import math
from pathlib import Path

from panda3d.core import (
    AmbientLight,
    ClockObject,
    DirectionalLight,
    Filename,
    NodePath,
    Texture,
    TextureStage,
    TransparencyAttrib,
    Vec3,
)

from . import meshes


TEAL = (0.13, 0.53, 0.54, 1)
INK = (0.027, 0.235, 0.25, 1)
LEMON = (0.965, 0.847, 0.29, 1)
CREAM = (1.0, 0.957, 0.847, 1)
CORAL = (0.937, 0.506, 0.345, 1)
LINE_WHITE = (0.96, 0.98, 0.95, 1)


class PlayerRig:
    """Zawodnik z prostym szkieletem: miednica, tułów, ręce, nogi i rakieta."""

    def __init__(self, scene: "TennisScene", player: int):
        self.scene = scene
        self.player = player
        self.root = scene.root.attachNewNode(f"player-{player + 1}")
        self.body = self.root.attachNewNode("body")
        self.stride_phase = 0.0
        self.last_position: tuple[float, float] | None = None
        self.smoothed_velocity = [0.0, 0.0]
        self.hand = "prawa"
        self._build()

    # ----------------------------------------------------------- budowa
    def _part(self, geom_node, parent, color=None, texture=None, tex_scale=None, pos=(0, 0, 0)):
        node = parent.attachNewNode(geom_node)
        node.setPos(*pos)
        if texture is not None:
            node.setTexture(TextureStage.getDefault(), texture, 1)
            if tex_scale:
                node.setTexScale(TextureStage.getDefault(), *tex_scale)
            node.setColor(*(color or (1, 1, 1, 1)))
        elif color is not None:
            node.setColor(*color)
            node.setTextureOff(1)
        return node

    def _build(self) -> None:
        scene = self.scene
        p = self.player
        jersey_color = ((0.20, 0.80, 0.77, 1), (0.98, 0.50, 0.32, 1))[p]
        accent = (CREAM, LEMON)[p]
        skin = ((0.80, 0.56, 0.40, 1), (0.62, 0.42, 0.30, 1))[p]
        hair = ((0.10, 0.07, 0.05, 1), (0.16, 0.10, 0.06, 1))[p]
        shorts = (0.06, 0.10, 0.13, 1)
        jersey_tex = scene.player_textures[p]
        shorts_tex = scene.shorts_texture

        # Cień pod zawodnikiem.
        shadow = self.root.attachNewNode(meshes.flat_quad("player-shadow", -0.55, -0.4, 0.55, 0.4, 0.015))
        shadow.setTexture(scene.shadow_texture, 1)
        shadow.setColor(0, 0, 0, 0.55)
        shadow.setTransparency(TransparencyAttrib.MAlpha)
        shadow.setDepthWrite(False)
        shadow.setLightOff(1)
        shadow.setBin("fixed", 1)
        self.shadow = shadow

        self.pelvis = self.body.attachNewNode("pelvis")
        self.pelvis.setZ(0.98)
        self._part(meshes.ellipsoid("shorts", 0.20, 0.135, 0.16), self.pelvis, (1, 1, 1, 1) if shorts_tex else shorts,
                   shorts_tex, (2, 1), (0, 0, -0.02))
        self._part(meshes.ellipsoid("waistband", 0.192, 0.128, 0.03), self.pelvis, (0.03, 0.06, 0.08, 1), pos=(0, 0, 0.11))

        self.spine = self.pelvis.attachNewNode("spine")
        self.spine.setZ(0.10)
        self._part(meshes.limb("torso", 0.42, 0.205, 0.175, 18, depth_scale=0.62), self.spine,
                   (1, 1, 1, 1) if jersey_tex else jersey_color, jersey_tex, (2, 2), (0, 0, 0.47))
        if jersey_tex is not None:
            self.spine.find("**/torso").setColor(*jersey_color)
        self._part(meshes.ellipsoid("collar", 0.085, 0.07, 0.03), self.spine, accent, pos=(0, 0.01, 0.50))
        neck_base = self.spine.attachNewNode("neck")
        neck_base.setZ(0.50)
        self._part(meshes.limb("neck", 0.08, 0.055, 0.06, 10), neck_base, skin, pos=(0, 0, 0.07))
        self.head = neck_base.attachNewNode("head")
        self.head.setZ(0.16)
        self._part(meshes.ellipsoid("head", 0.112, 0.122, 0.135), self.head, skin)
        self._part(meshes.ellipsoid("hair", 0.118, 0.128, 0.09), self.head, hair, pos=(0, -0.012, 0.055))
        self._part(meshes.ellipsoid("headband", 0.118, 0.128, 0.022), self.head, accent, pos=(0, 0, 0.045))
        for eye_x in (-0.042, 0.042):
            self._part(meshes.ellipsoid("eye", 0.014, 0.008, 0.016), self.head, (0.05, 0.06, 0.07, 1), pos=(eye_x, 0.112, 0.01))
        self._part(meshes.ellipsoid("nose", 0.016, 0.02, 0.022), self.head, skin, pos=(0, 0.122, -0.02))

        self.legs = []
        for side in (-1, 1):
            hip = self.pelvis.attachNewNode("hip")
            hip.setPos(side * 0.105, 0, -0.04)
            self._part(meshes.limb("thigh", 0.44, 0.085, 0.062, 12), hip, skin)
            self._part(meshes.limb("short-leg", 0.20, 0.105, 0.095, 12), hip, (1, 1, 1, 1) if shorts_tex else shorts,
                       shorts_tex, (1, 1), (0, 0, 0.02))
            knee = hip.attachNewNode("knee")
            knee.setZ(-0.44)
            self._part(meshes.limb("calf", 0.42, 0.062, 0.045, 12), knee, skin)
            self._part(meshes.limb("sock", 0.10, 0.05, 0.048, 10), knee, CREAM, pos=(0, 0, -0.30))
            ankle = knee.attachNewNode("ankle")
            ankle.setZ(-0.44)
            self._part(meshes.box("shoe", 0.11, 0.27, 0.085, bevel_normals=True), ankle, (0.95, 0.95, 0.92, 1), pos=(0, 0.05, -0.03))
            self._part(meshes.box("shoe-accent", 0.112, 0.20, 0.03), ankle, jersey_color, pos=(0, 0.03, 0.0))
            self._part(meshes.box("sole", 0.115, 0.275, 0.022), ankle, INK, pos=(0, 0.05, -0.04))
            self.legs.append((hip, knee, ankle))

        self.arms = {}
        for side in (-1, 1):
            shoulder = self.spine.attachNewNode("shoulder")
            shoulder.setPos(side * 0.215, 0, 0.43)
            self._part(meshes.ellipsoid("deltoid", 0.075, 0.07, 0.075), shoulder,
                       (1, 1, 1, 1) if jersey_tex else jersey_color, jersey_tex)
            if jersey_tex is not None:
                shoulder.find("**/deltoid").setColor(*jersey_color)
            self._part(meshes.limb("upper-arm", 0.29, 0.054, 0.044, 12), shoulder, skin)
            self._part(meshes.limb("sleeve", 0.11, 0.07, 0.064, 12), shoulder,
                       (1, 1, 1, 1) if jersey_tex else jersey_color, jersey_tex, pos=(0, 0, 0.01))
            if jersey_tex is not None:
                shoulder.find("**/sleeve").setColor(*jersey_color)
            elbow = shoulder.attachNewNode("elbow")
            elbow.setZ(-0.29)
            self._part(meshes.limb("forearm", 0.26, 0.044, 0.036, 12), elbow, skin)
            self._part(meshes.limb("wristband", 0.05, 0.043, 0.043, 10), elbow, accent, pos=(0, 0, -0.19))
            hand = elbow.attachNewNode("hand")
            hand.setZ(-0.28)
            self._part(meshes.ellipsoid("hand", 0.04, 0.03, 0.055), hand, skin)
            self.arms[side] = (shoulder, elbow, hand)

        self.racket = scene.make_racket(p)
        self.set_hand("prawa")

    def set_hand(self, hand: str) -> None:
        self.hand = "lewa" if hand == "lewa" else "prawa"
        # Ręka dominująca: prawa postaci to +X w lokalnym układzie (postać patrzy na +Y).
        self.dominant_side = 1 if self.hand == "prawa" else -1
        hand_node = self.arms[self.dominant_side][2]
        self.racket.reparentTo(hand_node)
        self.racket.setPos(0, 0, -0.02)
        self.racket.setHpr(0, 0, 0)

    # -------------------------------------------------------- animacja
    def update(self, x: float, y: float, dt: float, now: float, swing: tuple[str, float],
               prepared: str, facing_positive: bool, ball=None) -> None:
        self.root.setPos(x, y, 0)
        self.root.setH(0 if facing_positive else 180)
        if self.last_position is not None and dt > 0:
            vx = (x - self.last_position[0]) / dt
            vy = (y - self.last_position[1]) / dt
        else:
            vx = vy = 0.0
        self.last_position = (x, y)
        k = min(1.0, dt * 12.0)
        self.smoothed_velocity[0] += (vx - self.smoothed_velocity[0]) * k
        self.smoothed_velocity[1] += (vy - self.smoothed_velocity[1]) * k
        svx, svy = self.smoothed_velocity
        speed = math.hypot(svx, svy)
        facing = 1.0 if facing_positive else -1.0
        # Prędkość w układzie postaci: lokalne +X to prawa strona, +Y przód.
        local_x = svx * facing
        local_y = svy * facing

        run = min(1.0, speed / 3.5)
        if speed > 0.2:
            self.stride_phase += dt * (5.0 + speed * 2.2)
        stride = math.sin(self.stride_phase)
        bounce = abs(math.cos(self.stride_phase)) * 0.05 * run
        idle = math.sin(now * 2.6) * 0.012
        crouch = 0.05 * (1.0 - run)
        self.pelvis.setZ(0.98 - crouch + bounce + idle * (1 - run))
        # Pochylenie w stronę ruchu: przód/tył (P) i bok (R).
        lean_p = max(-14.0, min(14.0, -local_y * 3.2))
        lean_r = max(-12.0, min(12.0, local_x * 3.0))
        self.body.setHpr(0, lean_p * 0.6, lean_r)
        self.spine.setHpr(0, 4.0 + lean_p * 0.4, 0)

        swing_kind, swing_start = swing
        elapsed = now - swing_start
        swing_t = elapsed / 0.42 if swing_kind else 2.0

        # Nogi: krok biegowy albo lekko ugięta pozycja gotowości.
        for index, (hip, knee, ankle) in enumerate(self.legs):
            phase = stride if index == 0 else -stride
            if run > 0.05:
                hip.setHpr(0, phase * 38 * run, (-1 if index == 0 else 1) * 2.0)
                knee.setP(-max(0.0, -math.sin(self.stride_phase + (0 if index == 0 else math.pi))) * 70 * run - 8)
                ankle.setP(10 * run * phase)
            else:
                hip.setHpr(0, 14, (-1 if index == 0 else 1) * 6.0)
                knee.setP(-24)
                ankle.setP(10)

        dom = self.dominant_side
        dom_shoulder, dom_elbow, dom_hand = self.arms[dom]
        off_shoulder, off_elbow, off_hand = self.arms[-dom]
        torso_yaw = 0.0
        if 0.0 <= swing_t <= 1.0 and swing_kind:
            torso_yaw = self._swing_pose(swing_kind, swing_t, dom)
        elif prepared:
            torso_yaw = self._prepared_pose(prepared, dom)
        elif run > 0.05:
            dom_shoulder.setHpr(0, 30 + stride * 28 * run, dom * 8)
            dom_elbow.setHpr(0, 70, 0)
            off_shoulder.setHpr(0, 20 - stride * 30 * run, -dom * 10)
            off_elbow.setHpr(0, 75, 0)
            self.racket.setHpr(0, -40, 0)
        else:
            # Gotowość: rakieta przed sobą, druga ręka podtrzymuje.
            dom_shoulder.setHpr(dom * 18, 38, dom * 6)
            dom_elbow.setHpr(0, 58, 0)
            off_shoulder.setHpr(-dom * 30, 42, -dom * 4)
            off_elbow.setHpr(0, 72, 0)
            self.racket.setHpr(0, -50, 0)
        self.spine.setH(torso_yaw)

    def _prepared_pose(self, kind: str, dom: int) -> float:
        dom_shoulder, dom_elbow, _ = self.arms[dom]
        off_shoulder, off_elbow, _ = self.arms[-dom]
        if kind == "serwis":
            dom_shoulder.setHpr(dom * -5, 165, dom * 10)
            dom_elbow.setHpr(0, 35, 0)
            off_shoulder.setHpr(0, 150, -dom * 8)
            off_elbow.setHpr(0, 5, 0)
            self.racket.setHpr(0, 0, 0)
            return dom * -10.0
        if kind == "forehand":
            dom_shoulder.setHpr(dom * -120, 82, 0)
            dom_elbow.setHpr(0, 25, 0)
            off_shoulder.setHpr(dom * 40, 70, 0)
            off_elbow.setHpr(0, 30, 0)
            self.racket.setHpr(0, 10, 0)
            return dom * -40.0
        dom_shoulder.setHpr(dom * 95, 70, 0)
        dom_elbow.setHpr(0, 45, 0)
        off_shoulder.setHpr(dom * 80, 60, 0)
        off_elbow.setHpr(0, 70, 0)
        self.racket.setHpr(0, 10, 0)
        return dom * 45.0

    def _swing_pose(self, kind: str, t: float, dom: int) -> float:
        dom_shoulder, dom_elbow, _ = self.arms[dom]
        off_shoulder, off_elbow, _ = self.arms[-dom]
        e = 0.5 - 0.5 * math.cos(math.pi * min(1.0, t * 1.15))
        if kind == "serwis":
            pitch = 170 - 150 * e
            dom_shoulder.setHpr(dom * (-5 + 40 * e), pitch, dom * 10)
            dom_elbow.setHpr(0, 30 * (1 - e) + 10, 0)
            off_shoulder.setHpr(0, 140 - 110 * e, -dom * 8)
            off_elbow.setHpr(0, 20 + 40 * e, 0)
            self.racket.setHpr(0, -10 * e, 0)
            self.spine.setP(4 + 18 * math.sin(math.pi * e))
            return dom * (-10 + 30 * e)
        if kind == "forehand":
            heading = dom * (-120 + 220 * e)
            dom_shoulder.setHpr(heading, 82 + 30 * e, 0)
            dom_elbow.setHpr(0, 25 + 45 * e, 0)
            off_shoulder.setHpr(dom * (40 - 60 * e), 70 - 30 * e, 0)
            off_elbow.setHpr(0, 30 + 40 * e, 0)
            self.racket.setHpr(0, 10 - 20 * e, 0)
            return dom * (-40 + 85 * e)
        heading = dom * (95 - 185 * e)
        dom_shoulder.setHpr(heading, 70 + 35 * e, 0)
        dom_elbow.setHpr(0, 45 - 30 * e, 0)
        off_shoulder.setHpr(dom * (80 - 30 * e), 60 - 25 * e, 0)
        off_elbow.setHpr(0, 70, 0)
        self.racket.setHpr(0, 10 - 20 * e, 0)
        return dom * (45 - 85 * e)


class TennisScene:
    COURT_HALF_WIDTH = 5.485
    SINGLES_HALF_WIDTH = 4.115
    COURT_HALF_LENGTH = 11.885
    SERVICE_LINE = 6.40
    LINE_WIDTH = 0.07
    NET_POST_X = 6.40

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
        self.shadow_texture = meshes.radial_texture("soft-shadow")
        self.net_texture = meshes.grid_texture("net-mesh", 64, 4, 1, (0.92, 0.95, 0.93), 0.85)
        self.string_texture = meshes.grid_texture("racket-strings", 64, 9, 1, (0.93, 0.96, 0.90), 0.95)

        self._build_court()
        self._build_net()
        self._build_stands()
        self.players = [PlayerRig(self, 0), PlayerRig(self, 1)]
        self.player_nodes = [rig.root for rig in self.players]
        self._build_ball()
        self.target_marker = self._make_marker()
        self.target_marker.hide()
        self.effects: list[tuple[NodePath, float, float, str]] = []
        self.time = 0.0
        self._set_lighting()
        self._set_camera()
        self.update((0.0, -11.9, 2.2), [0.0, 0.0], [-12.2, 12.2], [0.0, 0.0], None)

    # ---------------------------------------------------------- zasoby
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
            texture.setAnisotropicDegree(8)
        return texture

    def make_racket(self, player: int) -> NodePath:
        racket = NodePath(f"racket-{player + 1}")
        # Uchwyt w dłoni, głowa rakiety dalej wzdłuż przedramienia (−Z).
        handle = racket.attachNewNode(meshes.limb("handle", 0.22, 0.017, 0.019, 8))
        handle.setPos(0, 0, 0.06)
        if self.racket_grip_texture is not None:
            handle.setTexture(self.racket_grip_texture, 1)
            handle.setTexScale(TextureStage.getDefault(), 1, 3)
        else:
            handle.setColor(*INK)
        frame_color = ((0.95, 0.97, 0.93, 1), (0.98, 0.86, 0.36, 1))[player]
        throat = racket.attachNewNode(meshes.limb("throat", 0.14, 0.012, 0.012, 6))
        throat.setPos(0, 0, -0.16)
        throat.setColor(*frame_color)
        throat.setTextureOff(1)
        head = racket.attachNewNode("racket-head")
        head.setPos(0, 0, -0.45)
        frame = head.attachNewNode(meshes.elliptic_torus("frame", 0.125, 0.16, 0.012))
        frame.setColor(*frame_color)
        frame.setTextureOff(1)
        strings = head.attachNewNode(meshes.ellipse_card("strings", 0.118, 0.152))
        strings.setTexture(self.string_texture, 1)
        strings.setTransparency(TransparencyAttrib.MAlpha)
        strings.setTwoSided(True)
        strings.setColor(1, 1, 1, 1)
        strings.setLightOff(1)
        return racket

    # ------------------------------------------------------------ kort
    def _textured(self, node: NodePath, texture, scale) -> NodePath:
        if texture is not None:
            node.setTexture(TextureStage.getDefault(), texture, 1)
            node.setTexScale(TextureStage.getDefault(), *scale)
        return node

    def _build_court(self) -> None:
        hw, hl = self.COURT_HALF_WIDTH, self.COURT_HALF_LENGTH
        floor = self.root.attachNewNode(meshes.flat_quad("arena-floor", -16, -24, 16, 24, -0.03))
        self._textured(floor, self.apron_texture, (8, 12))
        floor.setColor(0.55, 0.62, 0.64, 1) if self.apron_texture else floor.setColor(0.05, 0.15, 0.17, 1)
        runoff = self.root.attachNewNode(meshes.flat_quad("court-runoff", -hw - 3.6, -hl - 6.2, hw + 3.6, hl + 6.2, -0.02))
        self._textured(runoff, self.court_texture, (4, 8))
        runoff.setColor(0.52, 0.62, 0.68, 1)
        court = self.root.attachNewNode(meshes.flat_quad("court-surface", -hw - 0.3, -hl - 0.3, hw + 0.3, hl + 0.3, -0.01))
        self._textured(court, self.court_texture, (3, 6))
        court.setColor(1.05, 1.08, 1.06, 1)

        lines = self.root.attachNewNode("court-lines")
        w = self.LINE_WIDTH
        singles = self.SINGLES_HALF_WIDTH
        service = self.SERVICE_LINE
        segments = [
            (-hw, -hl, hw, -hl), (-hw, hl, hw, hl),
            (-hw, -hl, -hw, hl), (hw, -hl, hw, hl),
            (-singles, -hl, -singles, hl), (singles, -hl, singles, hl),
            (-singles, -service, singles, -service), (-singles, service, singles, service),
            (0, -service, 0, service),
            (0, -hl, 0, -hl + 0.15), (0, hl, 0, hl - 0.15),
        ]
        for index, (x1, y1, x2, y2) in enumerate(segments):
            if x1 == x2:
                quad = meshes.flat_quad(f"line-{index}", x1 - w / 2, min(y1, y2) - w / 2, x1 + w / 2, max(y1, y2) + w / 2, 0.004)
            else:
                quad = meshes.flat_quad(f"line-{index}", min(x1, x2) - w / 2, y1 - w / 2, max(x1, x2) + w / 2, y1 + w / 2, 0.004)
            node = lines.attachNewNode(quad)
            node.setColor(*LINE_WHITE)
        lines.setTextureOff(1)
        lines.setLightOff(1)
        lines.setColorScale(0.97, 0.98, 0.95, 1)

    def _build_net(self) -> None:
        net_root = self.root.attachNewNode("net")
        post_x = self.NET_POST_X
        for x in (-post_x, post_x):
            post = net_root.attachNewNode(meshes.cylinder("net-post", 0.055, 1.10))
            post.setPos(x, 0, 0)
            post.setColor(0.18, 0.24, 0.26, 1)
            post.setTextureOff(1)
        # Siatka z ugięciem: 1,07 m przy słupkach, 0,914 m pośrodku.
        columns = 24
        mesh = net_root.attachNewNode("net-mesh")
        for i in range(columns):
            xa = -post_x + 2 * post_x * i / columns
            xb = -post_x + 2 * post_x * (i + 1) / columns
            za = self._net_height(xa)
            zb = self._net_height(xb)
            quad = meshes.vertical_quad(
                f"net-{i}",
                [(xa, 0, 0.03), (xb, 0, 0.03), (xb, 0, zb), (xa, 0, za)],
                [(xa * 6, 0), (xb * 6, 0), (xb * 6, zb * 6), (xa * 6, za * 6)],
                (0, -1, 0),
            )
            mesh.attachNewNode(quad)
        mesh.setTexture(self.net_texture, 1)
        mesh.setTransparency(TransparencyAttrib.MAlpha)
        mesh.setTwoSided(True)
        mesh.setLightOff(1)
        mesh.setColor(0.08, 0.12, 0.13, 1)
        mesh.setColorScale(1, 1, 1, 1)
        mesh.setDepthWrite(False)
        mesh.setBin("transparent", 5)
        tape = net_root.attachNewNode("net-tape")
        for i in range(columns):
            xa = -post_x + 2 * post_x * i / columns
            xb = -post_x + 2 * post_x * (i + 1) / columns
            za, zb = self._net_height(xa), self._net_height(xb)
            for normal, y in (((0, -1, 0), -0.012), ((0, 1, 0), 0.012)):
                tape.attachNewNode(meshes.vertical_quad(
                    "tape", [(xa, y, za - 0.07), (xb, y, zb - 0.07), (xb, y, zb + 0.01), (xa, y, za + 0.01)],
                    [(0, 0), (1, 0), (1, 1), (0, 1)], normal))
        tape.setColor(*LINE_WHITE)
        tape.setTextureOff(1)
        tape.setLightOff(1)
        strap = net_root.attachNewNode(meshes.vertical_quad(
            "center-strap", [(-0.03, -0.014, 0.03), (0.03, -0.014, 0.03), (0.03, -0.014, 0.92), (-0.03, -0.014, 0.92)],
            [(0, 0), (1, 0), (1, 1), (0, 1)], (0, -1, 0)))
        strap.setColor(*LINE_WHITE)
        strap.setTwoSided(True)
        strap.setLightOff(1)

    @staticmethod
    def _net_height(x: float) -> float:
        t = min(1.0, abs(x) / TennisScene.NET_POST_X)
        return 0.914 + (1.07 - 0.914) * t * t

    def _build_stands(self) -> None:
        stands = self.root.attachNewNode("stands")
        # Bandy wokół kortu: ciemny turkus z cytrynowym paskiem, bez napisów.
        board_h = 0.9
        for name, x0, y0, x1, y1 in (
            ("board-far", -10.8, 19.2, 10.8, 19.2),
            ("board-left", -10.8, -19.2, -10.8, 19.2),
            ("board-right", 10.8, 19.2, 10.8, -19.2),
        ):
            normal = (0, -1, 0) if y0 == y1 else ((1, 0, 0) if x0 < 0 else (-1, 0, 0))
            board = stands.attachNewNode(meshes.vertical_quad(
                name, [(x0, y0, 0), (x1, y1, 0), (x1, y1, board_h), (x0, y0, board_h)],
                [(0, 0), (1, 0), (1, 1), (0, 1)], normal))
            board.setColor(0.04, 0.24, 0.26, 1)
            board.setTwoSided(True)
            stripe = stands.attachNewNode(meshes.vertical_quad(
                name + "-stripe", [(x0, y0, 0.62), (x1, y1, 0.62), (x1, y1, 0.70), (x0, y0, 0.70)],
                [(0, 0), (1, 0), (1, 1), (0, 1)], normal))
            stripe.setPos(normal[0] * 0.01, normal[1] * 0.01, 0)
            stripe.setColor(*LEMON)
            stripe.setTwoSided(True)
        stands.setTextureOff(1)

        if self.audience_texture is None:
            return
        tiers = 5
        tier_h, tier_d = 0.62, 0.95
        crowd = self.root.attachNewNode("crowd")
        for name, origin, heading, half in (
            ("far", (0, 19.5, 0), 0, 11.0),
            ("left", (-11.1, 0, 0), 90, 19.5),
            ("right", (11.1, 0, 0), -90, 19.5),
        ):
            block = crowd.attachNewNode(f"stand-{name}")
            block.setPos(*origin)
            block.setH(heading)
            for tier in range(tiers):
                y = tier * tier_d
                z0 = 0.35 + tier * tier_h
                row = tier % 4
                v0, v1 = 1.0 - (row + 1) * 0.25, 1.0 - row * 0.25
                repeat = half * 2 / 2.6
                riser = block.attachNewNode(meshes.vertical_quad(
                    "riser", [(-half, y, z0), (half, y, z0), (half, y, z0 + tier_h), (-half, y, z0 + tier_h)],
                    [(0, v0), (repeat, v0), (repeat, v1), (0, v1)], (0, -1, 0)))
                riser.setTexture(self.audience_texture, 1)
                shade = 0.72 + 0.07 * tier
                riser.setColor(shade, shade, shade, 1)
                step = block.attachNewNode(meshes.flat_quad("step", -half, y, half, y + tier_d, z0 + tier_h))
                step.setColor(0.05, 0.17, 0.19, 1)
                step.setTextureOff(1)
            back = block.attachNewNode(meshes.vertical_quad(
                "back-wall", [(-half, tiers * tier_d, 0), (half, tiers * tier_d, 0),
                              (half, tiers * tier_d, 0.35 + tiers * tier_h + 1.6), (-half, tiers * tier_d, 0.35 + tiers * tier_h + 1.6)],
                [(0, 0), (1, 0), (1, 1), (0, 1)], (0, -1, 0)))
            back.setColor(0.03, 0.13, 0.15, 1)
            back.setTextureOff(1)
            front = block.attachNewNode(meshes.vertical_quad(
                "front", [(-half, 0, 0), (half, 0, 0), (half, 0, 0.35), (-half, 0, 0.35)],
                [(0, 0), (1, 0), (1, 1), (0, 1)], (0, -1, 0)))
            front.setColor(0.03, 0.18, 0.2, 1)
            front.setTextureOff(1)
        crowd.setTwoSided(True)

    # ------------------------------------------------------------ piłka
    def _build_ball(self) -> None:
        self.ball = self.root.attachNewNode(meshes.ellipsoid("ball", 0.19, 0.19, 0.19, 12, 18, (2, 2)))
        if self.ball_texture is not None:
            self.ball.setTexture(self.ball_texture, 1)
            self.ball.setColor(1, 1, 1, 1)
        else:
            self.ball.setColor(0.86, 0.92, 0.25, 1)
        self.ball.setLightOff(1)
        self.ball.setColorScale(1.08, 1.08, 1.0, 1)
        self.ball_shadow = self.root.attachNewNode(meshes.flat_quad("ball-shadow", -0.3, -0.3, 0.3, 0.3, 0.012))
        self.ball_shadow.setTexture(self.shadow_texture, 1)
        self.ball_shadow.setTransparency(TransparencyAttrib.MAlpha)
        self.ball_shadow.setDepthWrite(False)
        self.ball_shadow.setLightOff(1)
        self.ball_shadow.setBin("fixed", 2)
        self.trail = []
        for i in range(7):
            ghost = self.root.attachNewNode(meshes.ellipsoid("ball-trail", 0.15, 0.15, 0.15, 6, 8))
            ghost.setColor(0.95, 1.0, 0.55, 1)
            ghost.setTransparency(TransparencyAttrib.MAlpha)
            ghost.setLightOff(1)
            ghost.setDepthWrite(False)
            ghost.setAlphaScale(0.0)
            ghost.setScale(1.0 - i * 0.1)
            self.trail.append(ghost)
        self.trail_history: list[tuple[float, float, float]] = []

    def _make_marker(self) -> NodePath:
        marker = self.root.attachNewNode("contact-marker")
        ring_node = marker.attachNewNode(meshes.ring("marker-ring", 0.55, 0.68))
        ring_node.setZ(0.02)
        dot = marker.attachNewNode(meshes.disc("marker-dot", 0.12))
        dot.setZ(0.021)
        marker.setTransparency(TransparencyAttrib.MAlpha)
        marker.setLightOff(1)
        marker.setTextureOff(1)
        marker.setDepthWrite(False)
        marker.setBin("fixed", 3)
        return marker

    # ------------------------------------------------------ światło/kamera
    def _set_lighting(self) -> None:
        ambient = AmbientLight("ambient")
        ambient.setColor((0.52, 0.56, 0.58, 1))
        self.root.setLight(self.root.attachNewNode(ambient))
        key = DirectionalLight("key-light")
        key.setColor((0.80, 0.78, 0.70, 1))
        key_node = self.root.attachNewNode(key)
        key_node.setHpr(-35, -55, 0)
        self.root.setLight(key_node)
        fill = DirectionalLight("fill-light")
        fill.setColor((0.22, 0.30, 0.34, 1))
        fill_node = self.root.attachNewNode(fill)
        fill_node.setHpr(140, -30, 0)
        self.root.setLight(fill_node)
        try:
            gsg = self.base.win.getGsg()
            if gsg is not None and gsg.getSupportsBasicShaders():
                self.root.setShaderAuto()
        except Exception:
            pass

    def _set_camera(self) -> None:
        self.base.camLens.setFov(50)
        self.base.camLens.setNearFar(0.3, 200)
        self.camera_offset = 0.0
        self._place_camera()

    def _place_camera(self) -> None:
        offset = self.camera_offset
        self.base.camera.setPos(0, -29.6 + offset, 14.0)
        self.base.camera.lookAt(0, -0.9 + offset, 0.0)

    # ------------------------------------------------------- aktualizacja
    def set_hands(self, hands: list[str]) -> None:
        for rig, hand in zip(self.players, hands):
            rig.set_hand(hand)

    def update(self, ball, positions: list[float], depths: list[float], racket_angles: list[float],
               target, target_side: int = 1, swings=None, prepared=None, ball_visible: bool = True):
        dt = max(0.0, min(0.05, ClockObject.getGlobalClock().getDt()))
        self.time += dt
        bx, by, bz = ball[0], ball[1], max(0.19, ball[2])
        self.ball.setPos(bx, by, bz)
        self.ball.setH(self.ball.getH() + dt * 540)
        height = max(0.0, bz - 0.19)
        self.ball_shadow.setPos(bx, by, 0)
        self.ball_shadow.setScale(1.0 + height * 0.18)
        self.ball_shadow.setAlphaScale(max(0.18, 0.62 - height * 0.08))
        self.ball.show() if ball_visible else self.ball.hide()
        self.ball_shadow.show() if ball_visible else self.ball_shadow.hide()

        self.trail_history.insert(0, (bx, by, bz))
        del self.trail_history[len(self.trail) * 2 + 2:]
        for index, ghost in enumerate(self.trail):
            source = (index + 1) * 2
            if source < len(self.trail_history) and ball_visible:
                px, py, pz = self.trail_history[source]
                moved = math.dist((px, py, pz), (bx, by, bz))
                ghost.setPos(px, py, pz)
                ghost.setAlphaScale(max(0.0, 0.32 - index * 0.045) if moved > 0.3 else 0.0)
            else:
                ghost.setAlphaScale(0.0)

        # Kamera cofa się płynnie, gdy bliższy zawodnik schodzi głęboko za linię.
        desired = min(0.0, depths[0] + 12.4) * 0.95
        self.camera_offset += (desired - self.camera_offset) * min(1.0, dt * 2.5)
        self._place_camera()

        swings = swings or [("", -10.0), ("", -10.0)]
        prepared = prepared or ["", ""]
        for i, rig in enumerate(self.players):
            rig.update(positions[i], depths[i], dt, self.time_reference(), swings[i], prepared[i], i == 0)

        if target is None:
            self.target_marker.hide()
        else:
            if isinstance(target, (tuple, list)):
                tx, ty, owner = target
            else:
                tx, ty, owner = target, (-12.2 if target_side == 0 else 12.2), target_side
            self.target_marker.show()
            self.target_marker.setPos(tx, ty, 0)
            pulse = 1.0 + math.sin(self.time * 7.0) * 0.06
            self.target_marker.setScale(pulse)
            color = (0.30, 0.93, 0.80, 0.85) if owner == 0 else (0.98, 0.62, 0.44, 0.85)
            self.target_marker.setColor(*color)
        self._update_effects(dt)

    # Czas animacji zamachów musi być tym samym zegarem co mecz.
    match_time = 0.0

    def time_reference(self) -> float:
        return self.match_time

    def flash(self, position, color=(0.4, 1.0, 0.8, 1), size: float = 0.45, kind: str = "hit"):
        if kind in ("bounce", "miss"):
            node = self.root.attachNewNode(meshes.ring("bounce-ring", 0.16, 0.26 if kind == "bounce" else 0.34))
            node.setPos(position[0], position[1], 0.02)
            duration = 0.55 if kind == "bounce" else 0.7
            kind = "bounce"
        else:
            node = self.root.attachNewNode(meshes.ellipsoid("hit-flash", 1, 1, 1, 8, 12))
            node.setPos(*position)
            node.setScale(size)
            duration = 0.28 if kind == "hit" else 0.5
        node.setColor(*color)
        node.setTransparency(TransparencyAttrib.MAlpha)
        node.setLightOff(1)
        node.setTextureOff(1)
        node.setDepthWrite(False)
        node.setBin("fixed", 4)
        self.effects.append((node, self.time, duration, kind))

    def _update_effects(self, dt: float) -> None:
        alive = []
        for node, start, duration, kind in self.effects:
            t = (self.time - start) / duration
            if t >= 1.0:
                node.removeNode()
                continue
            if kind == "bounce":
                node.setScale(1.0 + t * 3.0)
                node.setAlphaScale(0.85 * (1.0 - t))
            else:
                node.setAlphaScale(0.75 * (1.0 - t))
                node.setScale(node.getScale() * (1.0 + dt * 2.5))
            alive.append((node, start, duration, kind))
        self.effects = alive
