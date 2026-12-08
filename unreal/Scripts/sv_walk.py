"""Real concrete you can climb in the bowl (UE 5.3), used by make_walkable.py.

The venue model's seating decks are smooth ramps (no treads, no aisle stairs). This adds, in the venue frame of the
bowl seats (seats.json, the same transforms the seats and the crowd use):
  - a concrete tread under every seat: the step its row stands on, riser down to the row in front (looks only);
  - aisle stairs in the gaps between sections: each row's tread carried across the aisle plus the intermediate steps
    up to the next row (rises of 20 cm or less), solid;
  - stair flights where an aisle meets the rest of the building: from the top row on to the concourse behind the
    tier (up or down to it), and from the front row down to the floor in front of it, solid, 18 cm rises;
  - a 1.1 m rail along every front row and a back wall behind every top row where the edge drops away (no floor
    within a metre), so nobody walks off the front of a tier or the back of the building.
The stair towers and tunnels (build_circulation.py) count as part of the building, and where they meet an aisle
(the portals in content/venues/stadium_main/circulation.json) nothing is built across the way.
Every box is an instance of our own copy of the engine cube (/Engine assets are never edited).
"""
import collections
import json
import math
import os

import unreal

BLOCK = "/Game/Production/Walk/SM_SV_Block"
CONCRETE = "/Game/Venues/Stadium_Main/Sofi_stadium_B_C_Gray"
VENUE_SURFACES = ("Bowl", "BowlFrame", "InteriorStructure", "InteriorGlass", "Glass2", "Field", "FieldSurround", "Ground")
BUILT_SURFACES = ("Bowl_", "SM_Circ_", "SM_Suite_Shell")   # what the build adds to the model that people stand on
LABEL = "SV_Walk_"
AISLE_RISE = 20.0       # cm, most an aisle step rises
FLIGHT_RISE = 18.0      # cm, stair flights to the floors
FLIGHT_GOING = 30.0     # cm, tread depth of a flight
FLAT = 0.985            # normal.z of a floor you can stand on (~10 degrees)
WALKABLE = 0.94         # normal.z of a walkway you can walk on to (~20 degrees, the covered back of the lower bowl)
RAIL = 110.0            # cm, rail / back wall height above the tread
HEADROOM = 200.0
PORTALS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "content", "venues", "stadium_main",
                            "circulation.json")


class Surfaces:
    """The venue's triangles in the bowl frame, on a 3 m grid, for 'what floor is under here'."""

    def __init__(self, tris, cell=300.0):
        self.cell = cell
        self.grid = collections.defaultdict(list)
        for t in tris:
            xs, ys = (t[0][0], t[1][0], t[2][0]), (t[0][1], t[1][1], t[2][1])
            for gx in range(int(min(xs) // cell), int(max(xs) // cell) + 1):
                for gy in range(int(min(ys) // cell), int(max(ys) // cell) + 1):
                    self.grid[(gx, gy)].append(t)

    def hits(self, x, y):
        """(z, normal z) of every surface straight above or below (x, y)."""
        out = []
        for a, b, c in self.grid.get((int(x // self.cell), int(y // self.cell)), ()):
            d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(d) < 1e-6:
                continue
            l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d
            l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d
            l3 = 1.0 - l1 - l2
            if min(l1, l2, l3) < -1e-6:
                continue
            nx = (b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1])
            ny = (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2])
            nz = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            n = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            out.append((l1 * a[2] + l2 * b[2] + l3 * c[2], abs(nz) / n))
        return out

    def floor(self, x, y, lo, hi, flat=FLAT):
        """The highest floor (normal.z >= flat) between lo and hi with headroom above it, else None."""
        hs = self.hits(x, y)
        for z, nz in sorted(hs, reverse=True):
            if lo <= z <= hi and nz >= flat and not any(z + 10.0 < h < z + HEADROOM for h, _ in hs):
                return z
        return None

    def blocked(self, x, y, top):
        """Something you would walk into above a step whose top is at `top` (more than a step up, under head height)."""
        return any(top + 45.0 < h < top + HEADROOM for h, _ in self.hits(x, y))


def venue_triangles(sub, origin):
    tris = []
    for a in sub.get_all_level_actors():
        if a.get_actor_label() == "Floor_ConcreteSubfloor":  # the concert floor laid over the field
            o, e = a.get_actor_bounds(False)
            z = o.z + e.z - origin.z
            p = [(o.x - e.x - origin.x, o.y - e.y - origin.y, z), (o.x + e.x - origin.x, o.y - e.y - origin.y, z),
                 (o.x + e.x - origin.x, o.y + e.y - origin.y, z), (o.x - e.x - origin.x, o.y + e.y - origin.y, z)]
            tris += [(p[0], p[1], p[2]), (p[0], p[2], p[3])]
            continue
        if a.is_hidden_ed() if hasattr(a, "is_hidden_ed") else False:
            continue  # e.g. the original bowl that build_suites.py replaced
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            if isinstance(c, unreal.InstancedStaticMeshComponent) or not c.get_editor_property("visible"):
                continue
            m = c.get_editor_property("static_mesh")
            n = m.get_name().replace("SM_Stadium_Main_", "") if m else ""
            # Bowl_Suites: the bowl with the patio suites; SM_Suite_Shell_*: the suites' own floors and balconies;
            # SM_Circ_*, *_Circ: the stair towers and the parts cut for them
            if n not in VENUE_SURFACES and not n.startswith(BUILT_SURFACES) and not n.endswith("_Circ"):
                continue
            xf = c.get_world_transform()
            for s in range(m.get_num_sections(0)):
                v, t, _n, _uv, _tg = unreal.ProceduralMeshLibrary.get_section_from_static_mesh(m, 0, s)
                w = [xf.transform_location(p) for p in v]
                w = [(p.x - origin.x, p.y - origin.y, p.z - origin.z) for p in w]
                tris += [(w[t[k]], w[t[k + 1]], w[t[k + 2]]) for k in range(0, len(t) - 2, 3)]
    return tris


def block_mesh(h):
    """Our own 100 cm cube (pivot at its centre, simple box collision); the engine's cube is never edited."""
    eal = unreal.EditorAssetLibrary
    if not eal.does_asset_exist(BLOCK):
        if not eal.duplicate_asset("/Engine/BasicShapes/Cube", BLOCK):
            raise RuntimeError(f"could not copy the engine cube to {BLOCK}")
        m = eal.load_asset(BLOCK)
        bs = m.get_editor_property("body_setup")
        if bs:
            bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_DEFAULT)
        eal.save_loaded_asset(m)
    return eal.load_asset(BLOCK)


class Rows:
    """One section's rows in its own frame: f points the way the seats face (to the stage end), u along the row."""

    def __init__(self, sec, tread_cm):
        rows = collections.defaultdict(list)
        for x, y, z, yaw, row, _view in sec["seats"]:
            rows[row].append((x, y, z, yaw))
        yaws = sorted(p[3] for ps in rows.values() for p in ps)
        yaw = yaws[len(yaws) // 2]
        self.f = (math.cos(math.radians(yaw)), math.sin(math.radians(yaw)))
        self.u = (-self.f[1], self.f[0])
        self.keys = sorted(rows, key=lambda r: -sum(p[0] * self.f[0] + p[1] * self.f[1] for p in rows[r]) / len(rows[r]))
        self.seats, self.line, self.top, self.width = {}, {}, {}, {}
        for r in self.keys:
            ps = sorted(rows[r], key=lambda p: p[0] * self.u[0] + p[1] * self.u[1])
            self.seats[r] = ps
            self.line[r] = sum(p[0] * self.f[0] + p[1] * self.f[1] for p in ps) / len(ps)
            self.top[r] = sum(p[2] for p in ps) / len(ps) - tread_cm
            gaps = sorted(math.dist(ps[i][:2], ps[i + 1][:2]) for i in range(len(ps) - 1))
            self.width[r] = gaps[len(gaps) // 2] if gaps else 60.0
        pitches = [self.line[a] - self.line[b] for a, b in zip(self.keys, self.keys[1:])]
        good = sorted(p for p in pitches if 40.0 < p < 200.0)
        med = good[len(good) // 2] if good else 75.0
        self.pitch = {}
        for i, r in enumerate(self.keys):  # depth of row r: to the row behind it (the last row keeps the median)
            p = pitches[i] if i < len(pitches) else med
            self.pitch[r] = p if 40.0 < p < 200.0 else med

    def rise_up(self, i):
        return self.top[self.keys[i + 1]] - self.top[self.keys[i]] if i + 1 < len(self.keys) else None

    def rise_down(self, i):
        return self.top[self.keys[i]] - self.top[self.keys[i - 1]] if i > 0 else 60.0


def box(cx, cy, top, bottom, depth, width, yaw):
    """A block from `bottom` to `top`, `depth` along the facing direction, `width` along the row."""
    hgt = max(top - bottom, 2.0)
    return unreal.Transform(unreal.Vector(cx, cy, top - hgt / 2.0), unreal.Rotator(0.0, 0.0, yaw),
                            unreal.Vector(max(depth, 2.0) / 100.0, max(width, 2.0) / 100.0, hgt / 100.0))


def build(h, kit, venue_loc, seats_path, tread_cm, folder, add_instanced_component):
    """Treads, aisle stairs and flights. h: log/warn helpers. Returns a summary dict."""
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for a in list(sub.get_all_level_actors()):
        if a.get_actor_label().startswith(LABEL):
            sub.destroy_actor(a)
    seats = json.load(open(seats_path))
    surf = Surfaces(venue_triangles(sub, venue_loc))
    mesh = block_mesh(h)
    concrete = unreal.EditorAssetLibrary.load_asset(CONCRETE) if unreal.EditorAssetLibrary.does_asset_exist(CONCRETE) else None

    # every row end, per tier, to find the section across each aisle
    secs = [(sec, Rows(sec, tread_cm)) for sec in seats["sections"]]
    ends = collections.defaultdict(list)
    for sec, rw in secs:
        for r in rw.keys:
            ps = rw.seats[r]
            ends[sec["tier"]] += [(ps[0], sec["id"]), (ps[-1], sec["id"])]
    seat_grid = collections.defaultdict(list)
    for sec, rw in secs:
        for r in rw.keys:
            for p in rw.seats[r]:
                seat_grid[(int(p[0] // 300), int(p[1] // 300))].append(p)

    def seats_near(x, y, z0, z1, radius=40.0):
        for gx in (int(x // 300) - 1, int(x // 300), int(x // 300) + 1):
            for gy in (int(y // 300) - 1, int(y // 300), int(y // 300) + 1):
                for p in seat_grid.get((gx, gy), ()):
                    if math.hypot(p[0] - x, p[1] - y) < radius and z0 < p[2] < z1:
                        return True
        return False

    treads, aisles, flights, rails = [], [], [], []
    stats = collections.Counter()
    done_aisles = set()
    portals = []
    if os.path.exists(PORTALS_PATH):
        portals = [(q["at_m"][0] * 100.0, -q["at_m"][1] * 100.0, q["at_m"][2] * 100.0, q["radius_m"] * 100.0,
                    q.get("clear_m", 0.0) * 100.0)
                   for q in json.load(open(PORTALS_PATH)).get("portals", [])]

    def portal(x, y, z):
        """Is this where a stair or tunnel of the building meets the seats? Nothing is built across it."""
        return any(math.hypot(x - q[0], y - q[1]) < q[3] and abs(z - q[2]) < 200.0 for q in portals)

    def levelled(x, y, z):
        """Is this the head of an aisle that a tunnel has levelled to its own floor? An aisle block there would
        stand above that floor and leave less than a body's height under the soffit."""
        return any(q[4] > 0.0 and math.hypot(x - q[0], y - q[1]) < q[4] and abs(z - q[2]) < 100.0 for q in portals)

    def flight(x0, y0, t0, dx, dy, yaw, width, lo, hi, start_off):
        """Stairs from a tread (top t0, edge at (x0, y0)) along (dx, dy) to the first walkway between t0+lo and
        t0+hi that carries on for a metre. Returns 'built', 'level' or None."""
        for k in range(0, 33):
            d = start_off + k * 25.0
            x, y = x0 + dx * d, y0 + dy * d
            z = surf.floor(x, y, t0 + lo, t0 + hi, WALKABLE)
            if z is None:
                continue
            if any(surf.floor(x + dx * e, y + dy * e, z - 8.0 - 0.36 * e, z + 8.0 + 0.36 * e, WALKABLE) is None
                   for e in (50.0, 100.0)):
                continue
            rise = z - t0
            if abs(rise) <= 40.0:  # level with the tread, or one ordinary step up or down: bridge any gap
                if d > 5.0:
                    flights.append(box(x0 + dx * d / 2, y0 + dy * d / 2, max(t0, z), min(t0, z) - 30.0, d + 10.0, width, yaw))
                return "level"
            steps = []
            if rise > 0:  # up to a floor behind: the steps have to fit in the distance to it
                n = int(math.ceil(rise / FLIGHT_RISE))
                going = min(FLIGHT_GOING, (d + 10.0) / n)
                if going < 20.0:
                    return None
                for j in range(n):
                    top = t0 + rise * (j + 1) / n
                    s0, s1 = j * going, d + 10.0  # each riser at its place, the block runs on to the floor
                    mx, my = x0 + dx * (s0 + 10.0), y0 + dy * (s0 + 10.0)
                    if surf.blocked(mx, my, top) or seats_near(mx, my, top - 60.0, top + HEADROOM):
                        return None
                    steps.append(box(x0 + dx * (s0 + s1) / 2, y0 + dy * (s0 + s1) / 2, top, t0 - 20.0, s1 - s0, width, yaw))
            else:  # down: one step at a time until the floor under the next step is a step below it
                for j in range(60):
                    top = t0 - FLIGHT_RISE * j
                    s0, s1 = j * FLIGHT_GOING, (j + 1) * FLIGHT_GOING + 5.0
                    mx, my = x0 + dx * (s0 + 15.0), y0 + dy * (s0 + 15.0)
                    under = surf.floor(mx, my, top - 1200.0, top + 10.0, WALKABLE)
                    if j > 0 and under is not None and top - under <= FLIGHT_RISE + 2.0:
                        if seats_near(mx, my, under - 60.0, under + 150.0, 150.0):
                            return None  # that would land among another tier's seats
                        break
                    if surf.blocked(mx, my, top) or seats_near(mx, my, top - 60.0, top + HEADROOM, 40.0 if j < 3 else 80.0):
                        return None
                    base = (under if under is not None else top - 1200.0) - 20.0
                    steps.append(box(x0 + dx * (s0 + s1) / 2, y0 + dy * (s0 + s1) / 2, top, base, s1 - s0, width, yaw))
                else:
                    return None
            flights.extend(steps)
            return "built"
        return None

    def edge(x, y, top, f, off, depth, width, yaw, lo, hi):
        """A rail (front, off > 0) or back wall (off < 0) at a tread edge when no walkway carries on past it."""
        px, py = x + f[0] * (off + (40.0 if off > 0 else -40.0)), y + f[1] * (off + (40.0 if off > 0 else -40.0))
        if surf.floor(px, py, top + lo, top + hi, WALKABLE) is not None:
            return False
        if portal(x + f[0] * off, y + f[1] * off, top):
            stats["rails left out at a portal"] += 1
            return False
        c = off - depth / 2.0 if off > 0 else off - depth / 2.0
        rails.append(box(x + f[0] * c, y + f[1] * c, top + RAIL, top - 5.0, depth, width, yaw))
        return True

    for sec, rw in secs:
        tier = sec["tier"]
        for i, r in enumerate(rw.keys):
            p_r, t_r, w_r = rw.pitch[r], rw.top[r], rw.width[r]
            down = rw.rise_down(i)
            hgt = min(max(down + 15.0, 30.0), 160.0)
            for (x, y, z, yaw) in rw.seats[r]:
                f = (math.cos(math.radians(yaw)), math.sin(math.radians(yaw)))
                top = z - tread_cm
                treads.append(box(x + f[0] * 0.2 * p_r, y + f[1] * 0.2 * p_r, top, top - hgt, p_r + 1.0, w_r + 2.0, yaw))
                if i == 0 and edge(x, y, top, f, 0.7 * p_r, 10.0, w_r + 2.0, yaw, -100.0, 60.0):
                    stats["front rail blocks"] += 1
                if i == len(rw.keys) - 1 and edge(x, y, top, f, -0.3 * p_r, 20.0, w_r + 2.0, yaw, -100.0, 150.0):
                    stats["back wall blocks"] += 1
            up = rw.rise_up(i)
            for side, seat in ((-1, rw.seats[r][0]), (1, rw.seats[r][-1])):
                x, y, z, yaw = seat
                f = (math.cos(math.radians(yaw)), math.sin(math.radians(yaw)))
                u = (-f[1] * side, f[0] * side)  # along the row, out of the section
                near = [math.dist(seat[:2], q[0][:2]) for q in ends[tier]
                        if q[1] != sec["id"] and abs(q[0][2] - z) < 120.0 and math.dist(seat[:2], q[0][:2]) < 450.0]
                gap = min(near) if near else None
                if gap is not None and gap < w_r + 40.0:
                    continue  # the row runs on into the next section: no aisle here
                half = (gap - w_r) / 2.0 if gap is not None else 90.0
                half = min(max(half, 30.0), 160.0)
                ax, ay = x + u[0] * (w_r / 2 + half / 2), y + u[1] * (w_r / 2 + half / 2)
                top = z - tread_cm
                if levelled(ax, ay, top):
                    stats["aisle rows left to a tunnel's level floor"] += 1
                    continue
                if surf.floor(ax, ay, top - 300.0, top - 25.0, WALKABLE) is not None:
                    # the building has its own stair in this aisle, cut into the deck (the upper deck's entries from
                    # the landings below): a block here would wall it up
                    stats["aisle rows left to the building's own stairs"] += 1
                    continue
                aisles.append(box(ax + f[0] * 0.2 * p_r, ay + f[1] * 0.2 * p_r, top, top - hgt, p_r + 1.0, half + 2.0, yaw))
                stats["aisle rows"] += 1
                if up is not None and 0.0 < up < 150.0:
                    n = min(max(int(math.ceil(up / AISLE_RISE)), 1), 8)
                    for k in range(1, n):
                        d_k = p_r * (1.0 - k / n)
                        c = -0.3 * p_r + d_k / 2.0
                        aisles.append(box(ax + f[0] * c, ay + f[1] * c, top + up * k / n, top - 5.0, d_k + 1.0, half + 2.0, yaw))
                        stats["aisle steps"] += 1
                elif up is not None and up >= 150.0:
                    stats["aisle breaks over 1.5 m"] += 1
                # where the aisle meets the building: behind the top row, in front of the front row
                key = (tier, round(ax / 150.0), round(ay / 150.0), i == 0)
                if (i == len(rw.keys) - 1 or i == 0) and key not in done_aisles:
                    done_aisles.add(key)
                    if portal(ax, ay, top):
                        stats["aisle ends left to a portal"] += 1
                        continue
                    width = max(2 * half, 110.0)
                    if i == len(rw.keys) - 1:
                        res = flight(ax - f[0] * 0.3 * p_r, ay - f[1] * 0.3 * p_r, top, -f[0], -f[1], yaw, width,
                                     -700.0, 300.0, 0.0)
                        stats[f"top exits {res or 'none'}"] += 1
                        if not res:
                            edge(ax, ay, top, f, -0.3 * p_r, 20.0, half + 2.0, yaw, -100.0, 150.0)
                    if i == 0:
                        res = flight(ax + f[0] * 0.7 * p_r, ay + f[1] * 0.7 * p_r, top, f[0], f[1], yaw, width,
                                     -800.0, -12.0, 0.0)
                        stats[f"front entries {res or 'none'}"] += 1
                        if not res:
                            edge(ax, ay, top, f, 0.7 * p_r, 10.0, half + 2.0, yaw, -100.0, 60.0)

    def host(label, xf, solid):
        a = sub.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z))
        a.set_actor_label(LABEL + label)
        a.set_folder_path(f"{folder}/Walk")
        a.static_mesh_component.set_editor_property("mobility", unreal.ComponentMobility.STATIC)
        comp = add_instanced_component(a, label)
        comp.set_static_mesh(mesh)
        comp.set_editor_property("mobility", unreal.ComponentMobility.STATIC)
        if concrete:
            comp.set_material(0, concrete)
        comp.set_collision_profile_name("BlockAll" if solid else "NoCollision")
        if not solid:
            comp.set_editor_property("cast_shadow", False)
        for k in range(0, len(xf), 20000):
            comp.add_instances(xf[k:k + 20000], False)
        return len(xf)

    stats["treads"] = host("Treads", treads, False)
    stats["aisle blocks"] = host("Aisles", aisles, True)
    stats["flight blocks"] = host("Flights", flights, True)
    stats["rail blocks"] = host("Rails", rails, True)
    return stats
