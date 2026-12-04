"""Proceduralne bryły z normalnymi i UV do modeli zawodników, rakiet i kortu.

Wszystko powstaje w kodzie, bez zewnętrznych modeli. Bryły mają normalne,
więc oświetlenie (także per-piksel) daje czytelne, plastyczne kształty.
"""

from __future__ import annotations

import math

from panda3d.core import (
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    PNMImage,
    Texture,
)


class _Builder:
    def __init__(self, name: str):
        self.name = name
        self.data = GeomVertexData(name, GeomVertexFormat.getV3n3t2(), Geom.UHStatic)
        self.vertex = GeomVertexWriter(self.data, "vertex")
        self.normal = GeomVertexWriter(self.data, "normal")
        self.texcoord = GeomVertexWriter(self.data, "texcoord")
        self.triangles = GeomTriangles(Geom.UHStatic)
        self.count = 0

    def add(self, position, normal, uv) -> int:
        self.vertex.addData3(*position)
        nx, ny, nz = normal
        length = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        self.normal.addData3(nx / length, ny / length, nz / length)
        self.texcoord.addData2(*uv)
        self.count += 1
        return self.count - 1

    def tri(self, a: int, b: int, c: int) -> None:
        self.triangles.addVertices(a, b, c)

    def quad(self, a: int, b: int, c: int, d: int) -> None:
        self.triangles.addVertices(a, b, c)
        self.triangles.addVertices(a, c, d)

    def node(self) -> GeomNode:
        geom = Geom(self.data)
        geom.addPrimitive(self.triangles)
        node = GeomNode(self.name)
        node.addGeom(geom)
        return node


def ellipsoid(name: str, rx: float, ry: float, rz: float, rings: int = 14, segments: int = 20,
              uv_repeat: tuple[float, float] = (1.0, 1.0)) -> GeomNode:
    b = _Builder(name)
    for ring in range(rings + 1):
        phi = math.pi * ring / rings
        for seg in range(segments + 1):
            theta = 2 * math.pi * seg / segments
            nx = math.sin(phi) * math.cos(theta)
            ny = math.sin(phi) * math.sin(theta)
            nz = math.cos(phi)
            b.add((nx * rx, ny * ry, nz * rz), (nx / rx, ny / ry, nz / rz),
                  (seg / segments * uv_repeat[0], (1 - ring / rings) * uv_repeat[1]))
    row = segments + 1
    for ring in range(rings):
        for seg in range(segments):
            a = ring * row + seg
            b.quad(a, a + row, a + row + 1, a + 1)
    return b.node()


def limb(name: str, length: float, r_top: float, r_bottom: float, segments: int = 14,
         depth_scale: float = 1.0, uv_repeat: tuple[float, float] = (1.0, 1.0)) -> GeomNode:
    """Zwężany walec z zaokrąglonymi końcami, zwisający od (0,0,0) w dół (−Z)."""
    b = _Builder(name)
    profile = []
    cap_steps = 4
    for i in range(cap_steps + 1):
        a = math.pi / 2 * (1 - i / cap_steps)
        profile.append((r_top * math.cos(a), r_top * math.sin(a), math.sin(a)))
    for i in range(1, 6):
        t = i / 6
        r = r_top + (r_bottom - r_top) * t
        profile.append((r, -length * t, 0.0))
    for i in range(cap_steps + 1):
        a = -math.pi / 2 * (i / cap_steps)
        profile.append((r_bottom * math.cos(a), -length + r_bottom * math.sin(a), math.sin(a)))
    slope = (r_top - r_bottom) / max(1e-4, length)
    rows = len(profile)
    for index, (radius, z, nz_hint) in enumerate(profile):
        v = index / (rows - 1)
        for seg in range(segments + 1):
            theta = 2 * math.pi * seg / segments
            c, s = math.cos(theta), math.sin(theta)
            if nz_hint == 0.0:
                normal = (c, s * depth_scale, slope)
            else:
                horizontal = math.sqrt(max(0.0, 1 - nz_hint * nz_hint))
                normal = (c * horizontal, s * horizontal * depth_scale, nz_hint)
            b.add((c * radius, s * radius * depth_scale, z), normal,
                  (seg / segments * uv_repeat[0], (1 - v) * uv_repeat[1]))
    row = segments + 1
    for ring in range(rows - 1):
        for seg in range(segments):
            a = ring * row + seg
            b.quad(a, a + row, a + row + 1, a + 1)
    return b.node()


def cylinder(name: str, radius: float, height: float, segments: int = 16) -> GeomNode:
    """Pionowy walec od z=0 do z=height z pokrywami."""
    b = _Builder(name)
    for seg in range(segments + 1):
        theta = 2 * math.pi * seg / segments
        c, s = math.cos(theta), math.sin(theta)
        b.add((c * radius, s * radius, 0.0), (c, s, 0), (seg / segments, 0))
        b.add((c * radius, s * radius, height), (c, s, 0), (seg / segments, 1))
    for seg in range(segments):
        a = seg * 2
        b.quad(a, a + 2, a + 3, a + 1)
    top_center = b.add((0, 0, height), (0, 0, 1), (0.5, 0.5))
    ring = [b.add((math.cos(2 * math.pi * i / segments) * radius, math.sin(2 * math.pi * i / segments) * radius, height),
                  (0, 0, 1), (0.5, 0.5)) for i in range(segments)]
    for i in range(segments):
        b.tri(top_center, ring[i], ring[(i + 1) % segments])
    return b.node()


def box(name: str, sx: float, sy: float, sz: float, uv_scale: float = 1.0, bevel_normals: bool = False) -> GeomNode:
    """Prostopadłościan wyśrodkowany w x,y; od z=0 do z=sz."""
    b = _Builder(name)
    hx, hy = sx / 2, sy / 2
    faces = (
        ((0, -1, 0), [(-hx, -hy, 0), (hx, -hy, 0), (hx, -hy, sz), (-hx, -hy, sz)], (sx, sz)),
        ((0, 1, 0), [(hx, hy, 0), (-hx, hy, 0), (-hx, hy, sz), (hx, hy, sz)], (sx, sz)),
        ((-1, 0, 0), [(-hx, hy, 0), (-hx, -hy, 0), (-hx, -hy, sz), (-hx, hy, sz)], (sy, sz)),
        ((1, 0, 0), [(hx, -hy, 0), (hx, hy, 0), (hx, hy, sz), (hx, -hy, sz)], (sy, sz)),
        ((0, 0, 1), [(-hx, -hy, sz), (hx, -hy, sz), (hx, hy, sz), (-hx, hy, sz)], (sx, sy)),
        ((0, 0, -1), [(-hx, hy, 0), (hx, hy, 0), (hx, -hy, 0), (-hx, -hy, 0)], (sx, sy)),
    )
    for normal, corners, (w, h) in faces:
        uvs = ((0, 0), (w * uv_scale, 0), (w * uv_scale, h * uv_scale), (0, h * uv_scale))
        idx = []
        for corner, uv in zip(corners, uvs):
            n = normal
            if bevel_normals:
                n = (normal[0] + corner[0] * 0.6, normal[1] + corner[1] * 0.6, normal[2] + (corner[2] - sz / 2) * 0.6)
            idx.append(b.add(corner, n, uv))
        b.quad(*idx)
    return b.node()


def flat_quad(name: str, x0: float, y0: float, x1: float, y1: float, z: float = 0.0,
              uv: tuple[float, float, float, float] = (0, 0, 1, 1)) -> GeomNode:
    b = _Builder(name)
    u0, v0, u1, v1 = uv
    a = b.add((x0, y0, z), (0, 0, 1), (u0, v0))
    c = b.add((x1, y0, z), (0, 0, 1), (u1, v0))
    d = b.add((x1, y1, z), (0, 0, 1), (u1, v1))
    e = b.add((x0, y1, z), (0, 0, 1), (u0, v1))
    b.quad(a, c, d, e)
    return b.node()


def vertical_quad(name: str, points, uvs, normal) -> GeomNode:
    b = _Builder(name)
    idx = [b.add(p, normal, uv) for p, uv in zip(points, uvs)]
    b.quad(*idx)
    return b.node()


def disc(name: str, radius: float, segments: int = 28) -> GeomNode:
    b = _Builder(name)
    center = b.add((0, 0, 0), (0, 0, 1), (0.5, 0.5))
    ring = []
    for i in range(segments):
        a = 2 * math.pi * i / segments
        ring.append(b.add((math.cos(a) * radius, math.sin(a) * radius, 0), (0, 0, 1),
                          (0.5 + math.cos(a) * 0.5, 0.5 + math.sin(a) * 0.5)))
    for i in range(segments):
        b.tri(center, ring[i], ring[(i + 1) % segments])
    return b.node()


def ring(name: str, inner: float, outer: float, segments: int = 40) -> GeomNode:
    b = _Builder(name)
    idx = []
    for i in range(segments + 1):
        a = 2 * math.pi * i / segments
        c, s = math.cos(a), math.sin(a)
        idx.append((b.add((c * inner, s * inner, 0), (0, 0, 1), (i / segments, 0)),
                    b.add((c * outer, s * outer, 0), (0, 0, 1), (i / segments, 1))))
    for i in range(segments):
        b.quad(idx[i][0], idx[i + 1][0], idx[i + 1][1], idx[i][1])
    return b.node()


def elliptic_torus(name: str, rx: float, rz: float, tube: float, segments: int = 36, sides: int = 8) -> GeomNode:
    """Rama rakiety: torus o eliptycznym obwodzie w płaszczyźnie XZ."""
    b = _Builder(name)
    for i in range(segments + 1):
        a = 2 * math.pi * i / segments
        cx, cz = math.cos(a) * rx, math.sin(a) * rz
        # Normalna obwodu elipsy w płaszczyźnie XZ.
        nx, nz = math.cos(a) / rx, math.sin(a) / rz
        length = math.hypot(nx, nz)
        nx, nz = nx / length, nz / length
        for j in range(sides + 1):
            t = 2 * math.pi * j / sides
            ct, st = math.cos(t), math.sin(t)
            normal = (nx * ct, st, nz * ct)
            b.add((cx + normal[0] * tube, normal[1] * tube, cz + normal[2] * tube), normal, (i / segments, j / sides))
    row = sides + 1
    for i in range(segments):
        for j in range(sides):
            a = i * row + j
            b.quad(a, a + 1, a + row + 1, a + row)
    return b.node()


def ellipse_card(name: str, rx: float, rz: float, segments: int = 32) -> GeomNode:
    """Płaska elipsa w płaszczyźnie XZ (naciąg rakiety), z UV 0–1."""
    b = _Builder(name)
    center = b.add((0, 0, 0), (0, -1, 0), (0.5, 0.5))
    ring_idx = []
    for i in range(segments):
        a = 2 * math.pi * i / segments
        ring_idx.append(b.add((math.cos(a) * rx, 0, math.sin(a) * rz), (0, -1, 0),
                              (0.5 + math.cos(a) * 0.5, 0.5 + math.sin(a) * 0.5)))
    for i in range(segments):
        b.tri(center, ring_idx[(i + 1) % segments], ring_idx[i])
    return b.node()


# ----------------------------------------------------------- tekstury w kodzie
def grid_texture(name: str, size: int = 128, cells: int = 8, line: int = 2,
                 color=(1.0, 1.0, 1.0), alpha: float = 0.9) -> Texture:
    """Przezroczysta siatka (naciąg rakiety, siatka kortu) generowana lokalnie."""
    image = PNMImage(size, size, 4)
    image.fill(0, 0, 0)
    image.alphaFill(0.0)
    step = size / cells
    for i in range(size):
        for j in range(size):
            if (i % step) < line or (j % step) < line:
                image.setXelA(i, j, color[0], color[1], color[2], alpha)
    texture = Texture(name)
    texture.load(image)
    texture.setWrapU(Texture.WM_repeat)
    texture.setWrapV(Texture.WM_repeat)
    texture.setMinfilter(Texture.FT_linear_mipmap_linear)
    texture.setMagfilter(Texture.FT_linear)
    texture.setAnisotropicDegree(4)
    return texture


def radial_texture(name: str, size: int = 64, softness: float = 0.55) -> Texture:
    """Miękka plama cienia: czarny środek, przezroczyste brzegi."""
    image = PNMImage(size, size, 4)
    image.fill(0, 0, 0)
    center = (size - 1) / 2
    for i in range(size):
        for j in range(size):
            d = math.hypot(i - center, j - center) / center
            if d >= 1.0:
                a = 0.0
            elif d <= softness:
                a = 1.0
            else:
                a = 1.0 - (d - softness) / (1.0 - softness)
            image.setAlpha(i, j, a * a * (3 - 2 * a))
    texture = Texture(name)
    texture.load(image)
    texture.setWrapU(Texture.WM_clamp)
    texture.setWrapV(Texture.WM_clamp)
    return texture
