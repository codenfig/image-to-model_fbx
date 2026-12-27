"""Find arm joints by walking the mesh surface from the fingertips to the shoulder.

Rows of a silhouette cannot tell a hand from the hip behind it. Distance along the
surface can: a hand is near the thigh in space but far from it on the skin. Works for
A-, T- and arms-down poses while the arm is separate from the body, and declines
(returns None) when it is not, so the caller keeps its other estimate.
"""
import heapq

import numpy as np

# Fractions of the way from fingertips to shoulder joint (average adult proportions).
WRIST, ELBOW, KNUCKLES = .245, .577, .06


def surface_graph(points, edges):
    """Weld coincident vertices, then list neighbours with edge lengths."""
    size = float(np.ptp(points, axis=0).max())
    keys = np.round((points - points.min(0)) / max(size * 1e-6, 1e-12)).astype(np.int64)
    _, first, index = np.unique(keys, axis=0, return_index=True, return_inverse=True)
    index = index.reshape(-1)
    points = points[first]
    pairs = np.unique(np.sort(index[edges], axis=1), axis=0)
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]
    lengths = np.linalg.norm(points[pairs[:, 0]] - points[pairs[:, 1]], axis=1).tolist()
    near = [[] for _ in range(len(points))]
    for (a, b), length in zip(pairs.tolist(), lengths):
        near[a].append((b, length))
        near[b].append((a, length))
    return points, near


def distances(near, start):
    found = [float("inf")] * len(near)
    found[start] = 0.
    queue = [(0., start)]
    while queue:
        distance, vertex = heapq.heappop(queue)
        if distance > found[vertex]:
            continue
        for other, length in near[vertex]:
            total = distance + length
            if total < found[other]:
                found[other] = total
                heapq.heappush(queue, (total, other))
    return np.array(found)


def trace(points, near, from_crotch, sign, center, low, height):
    """{shoulder, elbow, wrist, hand} for one side, or None."""
    x, z = (points[:, 0] - center) * sign, (points[:, 2] - low) / height
    # Hands are the farthest skin from the crotch that is neither leg nor head.
    possible = (x > .06 * height) & (z > .28) & ((z < .84) | (x > .20 * height)) & np.isfinite(from_crotch)
    if possible.sum() < 20:
        return None
    candidates = np.flatnonzero(possible)
    tip = int(candidates[from_crotch[candidates].argmax()])
    along = distances(near, tip)
    step = .012 * height
    rings = []
    for d in np.arange(step, .62 * height, step):
        ring = points[np.abs(along - d) < step]
        if len(ring) < 4:
            return None
        middle = ring.mean(0)
        rings.append((d, middle, float(np.linalg.norm(ring - middle, axis=1).max())))
    # The arm ends where its cross-section suddenly takes in the torso.
    end = None
    for i, (d, middle, radius) in enumerate(rings):
        usual = np.median([r for _, _, r in rings[2:max(i, 5)]])
        if d > .16 * height and radius > max(1.7 * usual, .055 * height):
            end = i
            break
    if end is None or not .24 * height < rings[end][0] < .60 * height:
        return None
    # Step back from the bulge and carry the arm's own direction into the shoulder.
    last = max(end - 2, 3)
    d, armpit, _ = rings[last]
    direction = armpit - rings[max(last - 5, 0)][1]
    direction /= max(np.linalg.norm(direction), 1e-12)
    reach = d + .045 * height
    shoulder = armpit + direction * .045 * height
    if (shoulder[0] - center) * sign < .03 * height or not .55 < (shoulder[2] - low) / height < .92:
        return None

    def at(fraction):
        i = int(np.argmin([abs(r[0] - fraction * reach) for r in rings[:last + 1]]))
        return rings[i][1]

    return {"shoulder": shoulder, "elbow": at(ELBOW), "wrist": at(WRIST), "hand": at(KNUCKLES)}


def arms(obj, low, high, crotch):
    """Both arms in world space as {"shoulder.L": (x, y, z), ...}; a side that fails is absent."""
    world = np.array(obj.matrix_world)
    points = np.empty(len(obj.data.vertices) * 3)
    obj.data.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3) @ world[:3, :3].T + world[:3, 3]
    edges = np.empty(len(obj.data.edges) * 2, dtype=np.int64)
    obj.data.edges.foreach_get("vertices", edges)
    if len(points) < 200 or not len(edges):
        return {}
    points, near = surface_graph(points, edges.reshape(-1, 2))
    center, height = (low.x + high.x) / 2, high.z - low.z
    target = np.array([center, (low.y + high.y) / 2, low.z + crotch * height])
    from_crotch = distances(near, int(np.linalg.norm(points - target, axis=1).argmin()))
    found = {}
    for side, sign in (("L", 1), ("R", -1)):
        arm = trace(points, near, from_crotch, sign, center, low.z, height)
        for name, position in (arm or {}).items():
            found[f"{name}.{side}"] = position
    return found
