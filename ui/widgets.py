"""Small code-native flat UI primitives for Panda3D aspect2d."""

from __future__ import annotations

import math

from panda3d.core import (
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    TransparencyAttrib,
)


PIXELS_PER_UNIT = 360.0
DESIGN_ASPECT = 16.0 / 9.0


def pixel_position(aspect: float, x: float, y: float) -> tuple[float, float]:
    return x / PIXELS_PER_UNIT - aspect, 1.0 - y / PIXELS_PER_UNIT


def rounded_panel(parent, aspect: float, x: float, y: float, width: float, height: float,
                  radius: float, fill: tuple[float, float, float, float], name: str,
                  layer: int = 10):
    """Draw a flat rounded rectangle from code-native triangle geometry."""
    half_w = width / (2.0 * PIXELS_PER_UNIT)
    half_h = height / (2.0 * PIXELS_PER_UNIT)
    r = min(radius / PIXELS_PER_UNIT, half_w, half_h)
    corners = (
        (half_w-r, -half_h+r, -90.0, 0.0),
        (half_w-r, half_h-r, 0.0, 90.0),
        (-half_w+r, half_h-r, 90.0, 180.0),
        (-half_w+r, -half_h+r, 180.0, 270.0),
    )
    points = []
    segments = 7
    for cx, cz, start, end in corners:
        for index in range(segments + 1):
            angle = math.radians(start + (end - start) * index / segments)
            points.append((cx + math.cos(angle) * r, cz + math.sin(angle) * r))

    data = GeomVertexData(name, GeomVertexFormat.getV3(), Geom.UHStatic)
    writer = GeomVertexWriter(data, "vertex")
    writer.addData3(0.0, 0.0, 0.0)
    for px, pz in points:
        writer.addData3(px, 0.0, pz)
    triangles = GeomTriangles(Geom.UHStatic)
    count = len(points)
    for index in range(count):
        triangles.addVertices(0, index + 1, ((index + 1) % count) + 1)
    triangles.closePrimitive()
    geom = Geom(data)
    geom.addPrimitive(triangles)
    node = GeomNode(name)
    node.addGeom(geom)
    result = parent.attachNewNode(node)
    local_x, local_z = pixel_position(aspect, x, y)
    result.setPos(local_x, 0.0, local_z)
    result.setColor(*fill)
    result.setDepthTest(False)
    result.setDepthWrite(False)
    result.setBin("fixed", layer)
    if fill[3] < 1.0:
        result.setTransparency(TransparencyAttrib.MAlpha)
    return result
