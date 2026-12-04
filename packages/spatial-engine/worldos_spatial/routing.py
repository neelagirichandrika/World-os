"""Grid route planning on the floor plane (XZ).

Model (docs/SPATIAL_ENGINE.md, "Routing"):
- The agent is a disc of radius r on a grid of square cells. A cell is blocked when its square
  comes closer than r to any obstacle shape. Every point of a free cell is therefore at least r
  from every obstacle, and so is every straight move between the centres of two neighbouring
  free cells (orthogonal or diagonal), because that segment stays inside the two squares.
- Start cells are the free cells nearest the origin's outline (square distance < r + cell);
  goal cells likewise around the destination. The search is multi-source A* over 8 neighbours.
- The cell path is shortened by line-of-sight smoothing that only accepts a shortcut whose
  clearance is at least r (to within the 1 mm polygonal approximation of round buffers).
- The final route adds a short access leg from the origin's outline to the first cell and from
  the last cell to the destination's outline. Only these two legs may come closer than r.

Determinism: fixed neighbour order, heap entries (f, h, cell index), no randomness, all output
coordinates rounded to 1e-6 m.
"""

import heapq
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import shapely
from shapely.geometry import LineString, Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points, unary_union

from .errors import InvalidQuery, LimitExceeded
from .geometry import snap

DEFAULT_GRID_CELL_M = 0.25
BOUNDS_MARGIN_M = 1.0
MAX_GRID_CELLS = 500_000
_EPS = 1e-9
_LOS_EPS = 1e-6
_SQRT2 = math.sqrt(2.0)
_MOVES: tuple[tuple[int, int, float], ...] = (
    (1, 0, 1.0),
    (-1, 0, 1.0),
    (0, 1, 1.0),
    (0, -1, 1.0),
    (1, 1, _SQRT2),
    (1, -1, _SQRT2),
    (-1, 1, _SQRT2),
    (-1, -1, _SQRT2),
)


@dataclass(frozen=True)
class NavGrid:
    """Occupancy grid. Cell (i, j) has flat index j * nx + i and covers
    [x0 + i*cell, x0 + (i+1)*cell] x [z0 + j*cell, z0 + (j+1)*cell]."""

    x0: float
    z0: float
    cell: float
    nx: int
    nz: int
    radius: float
    blocked: np.ndarray  # bool, flat
    boxes: np.ndarray  # shapely Polygons, flat
    centers: np.ndarray  # shapely Points, flat
    obstacles: tuple[BaseGeometry, ...]
    walkable: BaseGeometry | None  # floor eroded by the radius; None = whole grid

    @property
    def size(self) -> int:
        return self.nx * self.nz

    def center(self, idx: int) -> tuple[float, float]:
        i, j = idx % self.nx, idx // self.nx
        return (self.x0 + (i + 0.5) * self.cell, self.z0 + (j + 0.5) * self.cell)

    def cells_near(self, shape: BaseGeometry, max_distance: float) -> np.ndarray:
        """Flat indices of cells whose square is closer than `max_distance` to `shape`."""
        bx0, bz0, bx1, bz1 = shape.bounds
        i_lo = max(0, math.floor((bx0 - max_distance - self.x0) / self.cell))
        i_hi = min(self.nx - 1, math.floor((bx1 + max_distance - self.x0) / self.cell))
        j_lo = max(0, math.floor((bz0 - max_distance - self.z0) / self.cell))
        j_hi = min(self.nz - 1, math.floor((bz1 + max_distance - self.z0) / self.cell))
        if i_lo > i_hi or j_lo > j_hi:
            return np.empty(0, dtype=np.int64)
        ii, jj = np.meshgrid(np.arange(i_lo, i_hi + 1), np.arange(j_lo, j_hi + 1))
        sub = (jj * self.nx + ii).ravel()
        d = shapely.distance(self.boxes[sub], shape)
        return np.asarray(sub[d < max_distance - _EPS], dtype=np.int64)


def build_grid(
    obstacles: Sequence[BaseGeometry],
    *,
    extent: tuple[float, float, float, float],
    floor: BaseGeometry | None,
    cell: float = DEFAULT_GRID_CELL_M,
    radius: float,
) -> NavGrid:
    """Rasterise obstacles (footprints, blocked zones) for an agent of `radius` meters.

    `extent` (min_x, min_z, max_x, max_z) is expanded by BOUNDS_MARGIN_M unless a `floor` is
    given, in which case the floor's bounds are used and everything off the floor (eroded by the
    radius) is blocked.
    """
    if not (math.isfinite(cell) and cell > 0):
        raise InvalidQuery(f"grid cell must be > 0 m, got {cell}")
    if not (math.isfinite(radius) and radius > 0):
        raise InvalidQuery(f"agent radius must be > 0 m, got {radius}")
    if floor is not None:
        min_x, min_z, max_x, max_z = floor.bounds
    else:
        min_x, min_z, max_x, max_z = extent
        min_x, min_z = min_x - BOUNDS_MARGIN_M, min_z - BOUNDS_MARGIN_M
        max_x, max_z = max_x + BOUNDS_MARGIN_M, max_z + BOUNDS_MARGIN_M
    x0 = math.floor(min_x / cell) * cell
    z0 = math.floor(min_z / cell) * cell
    nx = max(1, math.ceil((max_x - x0) / cell - 1e-9))
    nz = max(1, math.ceil((max_z - z0) / cell - 1e-9))
    if nx * nz > MAX_GRID_CELLS:
        raise LimitExceeded(
            f"routing grid would have {nx * nz} cells (limit {MAX_GRID_CELLS}); "
            f"use a larger grid cell than {cell} m"
        )
    ii, jj = np.meshgrid(np.arange(nx), np.arange(nz))
    left = x0 + ii.ravel() * cell
    bottom = z0 + jj.ravel() * cell
    boxes = np.asarray(shapely.box(left, bottom, left + cell, bottom + cell), dtype=object)
    centers = np.asarray(shapely.points(left + cell / 2, bottom + cell / 2), dtype=object)
    blocked = np.zeros(nx * nz, dtype=bool)

    walkable: BaseGeometry | None = None
    if floor is not None:
        walkable = floor.buffer(-radius)
        if walkable.is_empty:
            blocked[:] = True
        else:
            shapely.prepare(walkable)
            blocked |= ~shapely.covers(walkable, boxes)

    grid = NavGrid(
        x0=x0,
        z0=z0,
        cell=cell,
        nx=nx,
        nz=nz,
        radius=radius,
        blocked=blocked,
        boxes=boxes,
        centers=centers,
        obstacles=tuple(obstacles),
        walkable=walkable,
    )
    for shape in obstacles:
        blocked[grid.cells_near(shape, radius)] = True
    return grid


@dataclass(frozen=True)
class PlannedRoute:
    points: tuple[tuple[float, float], ...]  # (x, z), access legs included
    length_m: float
    cells_expanded: int


def _ring(grid: NavGrid, shape: BaseGeometry) -> np.ndarray:
    near = grid.cells_near(shape, grid.radius + grid.cell)
    return np.asarray(near[~grid.blocked[near]], dtype=np.int64)


def plan_route(
    grid: NavGrid, origin: BaseGeometry, destination: BaseGeometry
) -> PlannedRoute | None:
    """Shortest grid route from the outline of `origin` to the outline of `destination`.

    Returns None when no start cell, no goal cell, or no connecting path exists.
    """
    starts = _ring(grid, origin)
    goals = _ring(grid, destination)
    if starts.size == 0 or goals.size == 0:
        return None

    # Admissible, consistent heuristic: every goal cell centre is within
    # r + cell * (1 + sqrt(2)/2) of the destination, and moves cost at least their Euclidean length.
    slack = grid.radius + grid.cell * (1.0 + _SQRT2 / 2.0)
    h_all = np.maximum(shapely.distance(grid.centers, destination) - slack, 0.0).tolist()
    blocked = grid.blocked.tolist()
    goal_mask = bytearray(grid.size)
    for g in goals.tolist():
        goal_mask[g] = 1

    nx, nz, cell = grid.nx, grid.nz, grid.cell
    inf = math.inf
    g_cost = [inf] * grid.size
    parent = [-1] * grid.size
    closed = bytearray(grid.size)
    heap: list[tuple[float, float, int]] = []
    for s in starts.tolist():
        g_cost[s] = 0.0
        heap.append((h_all[s], h_all[s], s))
    heapq.heapify(heap)

    expanded = 0
    found = -1
    while heap:
        _, _, c = heapq.heappop(heap)
        if closed[c]:
            continue
        closed[c] = 1
        expanded += 1
        if goal_mask[c]:
            found = c
            break
        ci, cj = c % nx, c // nx
        gc = g_cost[c]
        for di, dj, step in _MOVES:
            ni, nj = ci + di, cj + dj
            if ni < 0 or nj < 0 or ni >= nx or nj >= nz:
                continue
            n = nj * nx + ni
            if blocked[n] or closed[n]:
                continue
            ng = gc + step * cell
            if ng < g_cost[n] - 1e-12:
                g_cost[n] = ng
                parent[n] = c
                heapq.heappush(heap, (ng + h_all[n], h_all[n], n))
    if found < 0:
        return None

    cells: list[int] = []
    c = found
    while c >= 0:
        cells.append(c)
        c = parent[c]
    cells.reverse()
    path = _smooth(grid, [grid.center(i) for i in cells])

    first = nearest_points(origin, Point(path[0]))[0]
    last = nearest_points(destination, Point(path[-1]))[0]
    points = [(first.x, first.y), *path, (last.x, last.y)]
    points = [(snap(x), snap(z)) for x, z in points]
    deduped = [points[0]]
    for p in points[1:]:
        if p != deduped[-1]:
            deduped.append(p)
    if len(deduped) == 1:
        deduped.append(deduped[0])
    length = sum(math.dist(a, b) for a, b in zip(deduped, deduped[1:], strict=False))
    return PlannedRoute(tuple(deduped), snap(length), expanded)


def _smooth(grid: NavGrid, path: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Greedy string pulling: from each kept point jump to the farthest point visible with full
    clearance. Consecutive cell centres are always visible by construction."""
    if len(path) <= 2:
        return path
    block = (
        unary_union([s.buffer(grid.radius - _LOS_EPS, quad_segs=16) for s in grid.obstacles])
        if grid.obstacles
        else None
    )
    if block is not None:
        shapely.prepare(block)

    def clear(a: tuple[float, float], b: tuple[float, float]) -> bool:
        seg = LineString([a, b])
        if block is not None and block.intersects(seg):
            return False
        return grid.walkable is None or bool(grid.walkable.covers(seg))

    out = [path[0]]
    i = 0
    while i < len(path) - 1:
        j = i + 1
        while j + 1 < len(path) and clear(path[i], path[j + 1]):
            j += 1
        out.append(path[j])
        i = j
    return out


def direct_line(
    origin: BaseGeometry,
    origin_ref: tuple[float, float],
    destination: BaseGeometry,
    destination_ref: tuple[float, float],
) -> LineString | None:
    """Straight line from reference point to reference point, trimmed to start where it leaves the
    origin's outline and end where it enters the destination's. None if they touch or overlap."""
    if origin_ref == destination_ref:
        return None
    full = LineString([origin_ref, destination_ref])
    start, end = 0.0, full.length
    inside_origin = full.intersection(origin)
    if not inside_origin.is_empty:
        start = max(full.project(Point(p)) for p in shapely.get_coordinates(inside_origin))
    inside_dest = full.intersection(destination)
    if not inside_dest.is_empty:
        end = min(full.project(Point(p)) for p in shapely.get_coordinates(inside_dest))
    if end <= start + _EPS:
        return None
    a = full.interpolate(start)
    b = full.interpolate(end)
    return LineString([(snap(a.x), snap(a.y)), (snap(b.x), snap(b.y))])


def distance_along(line: LineString, shape: BaseGeometry, corridor: BaseGeometry) -> float | None:
    """Distance from the start of `line` to where `shape` first enters `corridor`, or None if
    the shape does not overlap the corridor (touching does not count)."""
    if not shape.relate_pattern(corridor, "T********"):
        return None
    overlap = shape.intersection(corridor)
    return snap(min(line.project(Point(p)) for p in shapely.get_coordinates(overlap)))
