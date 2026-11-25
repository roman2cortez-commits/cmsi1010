"""K'tah Co-op: Dead City -- online co-op for up to 4 players.

One person HOSTS (their computer runs the zombies), and up to 3 friends
JOIN by typing the host's IP address. Everyone needs Python + pygame-ce
and a copy of this file.

Playing from different places: the easiest way is for everyone to install
Tailscale (free) and join the host's tailnet, then use the host's
Tailscale IP (starts with 100.). The other way is for the host to forward
TCP port 5555 on their router to their computer. The first time you host,
Windows may ask to let Python through the firewall: click Allow.

Controls
  Mouse : look around (up/down too)    WASD   : move
  Space : jump                         Shift  : dash
  Left click : shoot                   Right click : sniper zoom
  1-5 / mouse wheel : switch guns      R      : reload
  E (hold) : revive a downed teammate  F      : freeze horde (team)
  Q : throw decoy flare                Tab    : scoreboard
  Esc : menu (mouse back) / L in menu to leave
"""
import json
import math
import os
import random
import socket
from collections import deque
from dataclasses import dataclass

import pygame
import pygame.freetype

pygame.init()
WIDTH, HEIGHT = 1024, 768
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("K'tah Co-op: Dead City")
clock = pygame.time.Clock()
title_font = pygame.freetype.SysFont('impact,arialblack,arial', 120)
hud_font = pygame.freetype.SysFont('impact,arialblack,arial', 28)
small_font = pygame.freetype.SysFont('consolas,couriernew,arial', 18)

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(HERE, "ktah_coop_settings.json")
PORT = 5555
MAX_PLAYERS = 4

# ----- 3D view settings
VIEW_W, VIEW_H = 512, 384
COL_W = 2
NUM_RAYS = VIEW_W // COL_W
FOV = math.radians(70)
PLANE_LEN = math.tan(FOV / 2)
WALL_H = 2.0
TEX, TEX_H = 64, 128
SHADES = 10
SHADE_PER_UNIT = 0.45
FOG = (14, 16, 26)
MOUSE_SENS = 0.0025
PITCH_SENS = 0.6
PITCH_MAX = int(VIEW_H * 0.7)
TURN_SPEED = 2.6
GRAVITY = 14.0
JUMP_SPEED = 4.6
SNIPER_ZOOM = 3.0

MAP_W = MAP_H = 41
CENTER = (20.5, 20.5)
SPAWNS = [(20.5, 20.5), (19.5, 20.5), (21.5, 20.5), (20.5, 19.5)]

ALIVE, DOWN, DEAD = 0, 1, 2
BLEED_OUT = 30.0
REVIVE_TIME = 3.0
REVIVE_RANGE = 1.3

FREEZE_TIME, FREEZE_COOLDOWN = 4.0, 20.0
DECOY_TIME, DECOY_COOLDOWN = 5.0, 12.0
DASH_TIME, DASH_COOLDOWN = 0.18, 1.4

PLAYER_COLORS = [(90, 150, 255), (255, 90, 90), (90, 230, 120), (250, 210, 70)]

KINDS = ["walker", "runner", "brute", "boomer"]
ZOMBIE_TYPES = {
    "walker": dict(radius=0.30, speed=1.1, hp=2, damage=12, points=100,
                   height=0.95, body=26, skin=(120, 160, 90), shirt=(70, 80, 110)),
    "runner": dict(radius=0.25, speed=2.6, hp=1, damage=8, points=150,
                   height=0.90, body=20, skin=(170, 190, 100), shirt=(120, 50, 50)),
    "brute": dict(radius=0.45, speed=0.8, hp=12, damage=30, points=500,
                  height=1.30, body=40, skin=(90, 130, 80), shirt=(50, 50, 55)),
    "boomer": dict(radius=0.35, speed=1.4, hp=3, damage=0, points=250,
                   height=1.00, body=34, skin=(215, 150, 70), shirt=(150, 110, 60)),
}

WEAPON_ORDER = ["pistol", "shotgun", "rifle", "sniper", "rocket"]
WEAPONS = {
    "pistol": dict(name="PISTOL", dmg=1.0, rate=0.16, mag=12, start=60, reload=1.1,
                   spread=0.012, pellets=1, auto=False, pierce=1),
    "shotgun": dict(name="SHOTGUN", dmg=0.8, rate=0.75, mag=6, start=24, reload=1.6,
                    spread=0.08, pellets=8, auto=False, pierce=1),
    "rifle": dict(name="ASSAULT RIFLE", dmg=1.0, rate=0.09, mag=30, start=120, reload=1.5,
                  spread=0.025, pellets=1, auto=True, pierce=1),
    "sniper": dict(name="SNIPER RIFLE", dmg=7.0, rate=1.1, mag=5, start=20, reload=2.0,
                   spread=0.0, pellets=1, auto=False, pierce=5),
    "rocket": dict(name="ROCKET LAUNCHER", dmg=10.0, rate=1.2, mag=1, start=6, reload=1.8,
                   spread=0.0, pellets=1, auto=False, pierce=1),
}
ROCKET_SPEED = 14.0
ROCKET_RADIUS = 2.5
BOOMER_RADIUS = 2.2

PICKUP_STYLE = {
    "health": ((230, 50, 60), "+"),
    "ammo": ((230, 190, 50), "A"),
    "w_shotgun": ((240, 140, 60), "SG"),
    "w_rifle": ((90, 200, 255), "AR"),
    "w_sniper": ((150, 255, 150), "SR"),
    "w_rocket": ((255, 70, 70), "RL"),
}


# ================================================================ helpers

def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def mix(c1, c2, t):
    return tuple(int(clamp(a + (b - a) * t, 0, 255)) for a, b in zip(c1, c2))


def vary(color, rng, amount):
    return tuple(int(clamp(c + rng.randint(-amount, amount), 0, 255)) for c in color)


def r2(v, n=2):
    return round(v, n)


def draw_text(surf, text, font, size, color, shadow=True, **anchor):
    rect = font.get_rect(text, size=size)
    for key, value in anchor.items():
        setattr(rect, key, value)
    if shadow:
        font.render_to(surf, (rect.x + 2, rect.y + 2), text, (0, 0, 0), size=size)
    font.render_to(surf, rect, text, color, size=size)
    return rect


def star_points(cx, cy, outer, inner):
    pts = []
    for i in range(10):
        r = outer if i % 2 == 0 else inner
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    return pts


def load_settings():
    try:
        with open(SETTINGS_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(data):
    try:
        with open(SETTINGS_FILE, "w") as f:
            json.dump(data, f)
    except OSError:
        pass


def capture_mouse(on):
    pygame.event.set_grab(on)
    pygame.mouse.set_visible(not on)
    pygame.mouse.get_rel()


def local_ips():
    ips = set()
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith("127."):
                ips.add(ip)
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ips) or ["(couldn't find your IP)"]


# ================================================================ the city

def build_map():
    """Returns (grid, indoor, interiors).
    grid: 0 = open, 1 = outer wall, 2-5 = building walls, 6 = hedge,
          7 = interior wall.
    indoor[y][x] is True for open cells inside buildings."""
    rng = random.Random(2024)
    grid = [[0] * MAP_W for _ in range(MAP_H)]
    indoor = [[False] * MAP_W for _ in range(MAP_H)]
    interiors = []
    for y in range(MAP_H):
        for x in range(MAP_W):
            if x in (0, MAP_W - 1) or y in (0, MAP_H - 1):
                grid[y][x] = 1
    styles = ["hollow"] * 8 + ["solid"] * 5 + ["park"] * 3
    rng.shuffle(styles)
    for i, style in enumerate(styles):
        bx, by = i % 4, i // 4
        x0, y0 = bx * 10 + 2, by * 10 + 2
        if (bx, by) in ((1, 1), (2, 2), (1, 2), (2, 1)) and style == "park":
            style = "hollow"
        if style == "park":
            for _ in range(6):
                grid[y0 + rng.randint(0, 6)][x0 + rng.randint(0, 6)] = 6
            continue
        tex = rng.choice([2, 3, 4, 5])
        for y in range(y0, y0 + 7):
            for x in range(x0, x0 + 7):
                grid[y][x] = tex
        if style == "solid":
            if rng.random() < 0.5:
                for x in range(x0, x0 + 7):
                    grid[y0 + 3][x] = 0
            continue
        # Hollow building: clear out the inside
        cells = []
        for y in range(y0 + 1, y0 + 6):
            for x in range(x0 + 1, x0 + 6):
                grid[y][x] = 0
                indoor[y][x] = True
                cells.append((x, y))
        # Doors in two random sides
        sides = rng.sample(["n", "s", "e", "w"], 2)
        for side in sides:
            k = rng.randint(1, 5)
            if side == "n":
                dx, dy = x0 + k, y0
            elif side == "s":
                dx, dy = x0 + k, y0 + 6
            elif side == "e":
                dx, dy = x0 + 6, y0 + k
            else:
                dx, dy = x0, y0 + k
            grid[dy][dx] = 0
            indoor[dy][dx] = True
        # An interior wall with a gap, splitting it into two rooms
        if rng.random() < 0.7:
            gap = rng.randint(1, 5)
            for k in range(1, 6):
                if k != gap:
                    if rng.random() < 0.5:
                        grid[y0 + 3][x0 + k] = 7
                    else:
                        grid[y0 + 3][x0 + k] = 7
                    if (x0 + k, y0 + 3) in cells:
                        cells.remove((x0 + k, y0 + 3))
                    indoor[y0 + 3][x0 + k] = False
        interiors.append(cells)
    return grid, indoor, interiors


def reachable_from(grid, start):
    dist = [[-1] * MAP_W for _ in range(MAP_H)]
    sx, sy = int(start[0]), int(start[1])
    dist[sy][sx] = 0
    q = deque([(sx, sy)])
    while q:
        x, y = q.popleft()
        d = dist[y][x] + 1
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if grid[ny][nx] == 0 and dist[ny][nx] < 0:
                dist[ny][nx] = d
                q.append((nx, ny))
    return dist


class WorldMap:
    """Shared by the host's simulation and every player's renderer."""

    def __init__(self):
        self.grid, self.indoor, interiors = build_map()
        reach = reachable_from(self.grid, CENTER)
        self.outdoor_cells = [(x, y) for y in range(MAP_H) for x in range(MAP_W)
                              if reach[y][x] >= 0 and not self.indoor[y][x]]
        self.interiors = [[c for c in cells if reach[c[1]][c[0]] >= 0]
                          for cells in interiors]
        self.interiors = [c for c in self.interiors if c]

    def is_wall(self, x, y):
        ix, iy = int(x), int(y)
        if ix < 0 or iy < 0 or ix >= MAP_W or iy >= MAP_H:
            return True
        return self.grid[iy][ix] != 0

    def blocked(self, x, y, r):
        return (self.is_wall(x - r, y - r) or self.is_wall(x + r, y - r) or
                self.is_wall(x - r, y + r) or self.is_wall(x + r, y + r))

    def slide(self, obj, dx, dy, r):
        if not self.blocked(obj.x + dx, obj.y, r):
            obj.x += dx
        if not self.blocked(obj.x, obj.y + dy, r):
            obj.y += dy

    def ray_distance(self, ox, oy, dx, dy):
        mx, my = int(ox), int(oy)
        ddx = abs(1 / dx) if dx else 1e30
        ddy = abs(1 / dy) if dy else 1e30
        if dx < 0:
            stepx, sdx = -1, (ox - mx) * ddx
        else:
            stepx, sdx = 1, (mx + 1 - ox) * ddx
        if dy < 0:
            stepy, sdy = -1, (oy - my) * ddy
        else:
            stepy, sdy = 1, (my + 1 - oy) * ddy
        for _ in range(100):
            if sdx < sdy:
                dist = sdx
                sdx += ddx
                mx += stepx
            else:
                dist = sdy
                sdy += ddy
                my += stepy
            if self.grid[my][mx]:
                return dist
        return 80.0


# ================================================================ art

def noise(surf, rng, count, base, amount, size=2):
    w, h = surf.get_size()
    for _ in range(count):
        surf.fill(vary(base, rng, amount), (rng.randrange(w), rng.randrange(h), size, size))


def make_texture(kind, rng):
    s = pygame.Surface((TEX, TEX_H))
    lit, dark = (240, 200, 110), (24, 28, 38)
    if kind == 1:
        s.fill((72, 72, 76))
        noise(s, rng, 500, (72, 72, 76), 12)
        for y in range(0, TEX_H, 32):
            s.fill((50, 50, 54), (0, y, TEX, 2))
        s.fill((50, 50, 54), (0, 0, 2, TEX_H))
        for _ in range(3):
            color = rng.choice([(220, 60, 120), (60, 200, 220), (240, 200, 40)])
            pts = [(rng.randint(4, 60), rng.randint(70, 120)) for _ in range(4)]
            pygame.draw.lines(s, color, False, pts, 3)
        for x in range(0, TEX, 8):
            pygame.draw.line(s, (130, 130, 130), (x, 6), (x + 4, 0), 1)
            pygame.draw.line(s, (130, 130, 130), (x + 4, 0), (x + 8, 6), 1)
    elif kind == 2:
        s.fill((80, 70, 66))
        for row, y in enumerate(range(0, TEX_H, 6)):
            off = 0 if row % 2 else 8
            for x in range(-off, TEX, 16):
                s.fill(vary((118, 52, 40), rng, 14), (x + 1, y + 1, 14, 4))
        for y in range(10, TEX_H - 10, 28):
            for x in (8, 36):
                s.fill((40, 34, 32), (x - 2, y - 2, 24, 20))
                s.fill(lit if rng.random() < 0.3 else dark, (x, y, 20, 16))
                s.fill((40, 34, 32), (x + 9, y, 2, 16))
    elif kind == 3:
        s.fill((96, 98, 104))
        noise(s, rng, 300, (96, 98, 104), 10)
        for y in range(6, TEX_H, 24):
            s.fill((30, 38, 52), (0, y, TEX, 11))
            for x in range(0, TEX, 16):
                if rng.random() < 0.25:
                    s.fill((210, 220, 200), (x + 2, y + 2, 12, 7))
            s.fill((70, 72, 78), (0, y + 11, TEX, 2))
    elif kind == 4:
        s.fill((18, 38, 50))
        for y in range(0, TEX_H, 16):
            for x in range(0, TEX, 16):
                color = (170, 210, 190) if rng.random() < 0.2 else vary((24, 50, 64), rng, 8)
                s.fill(color, (x + 2, y + 2, 12, 12))
        for i in range(0, TEX, 16):
            s.fill((60, 90, 100), (i, 0, 2, TEX_H))
        for i in range(0, TEX_H, 16):
            s.fill((60, 90, 100), (0, i, TEX, 2))
    elif kind == 5:
        s.fill((84, 72, 96))
        noise(s, rng, 300, (84, 72, 96), 10)
        for y in range(10, TEX_H - 50, 26):
            for x in (8, 36):
                s.fill(lit if rng.random() < 0.35 else dark, (x, y, 20, 16))
        neon = rng.choice([(255, 60, 170), (60, 230, 255), (120, 255, 90)])
        s.fill((20, 20, 24), (0, TEX_H - 48, TEX, 48))
        s.fill(neon, (2, TEX_H - 46, TEX - 4, 4))
        s.fill((30, 60, 72), (4, TEX_H - 38, 38, 36))
        s.fill((60, 50, 40), (46, TEX_H - 38, 14, 38))
    elif kind == 6:
        s.fill((18, 52, 22))
        noise(s, rng, 900, (30, 80, 34), 22, 3)
    elif kind == 7:
        # Inside walls: old wallpaper, wood paneling, a picture, some blood
        s.fill((96, 84, 70))
        for x in range(0, TEX, 8):
            s.fill((84, 72, 60), (x, 0, 4, TEX_H))
        noise(s, rng, 200, (90, 78, 64), 10)
        s.fill((70, 46, 30), (0, TEX_H - 40, TEX, 40))
        s.fill((48, 30, 18), (0, TEX_H - 42, TEX, 3))
        for x in range(0, TEX, 16):
            s.fill((56, 36, 22), (x, TEX_H - 38, 2, 38))
        if rng.random() < 0.6:
            s.fill((150, 120, 50), (18, 40, 28, 22))
            s.fill(vary((60, 80, 110), rng, 30), (21, 43, 22, 16))
        for _ in range(3):
            pygame.draw.circle(s, (90, 20, 20), (rng.randint(5, 59), rng.randint(60, 100)),
                               rng.randint(2, 5))
    return s


def shaded_columns(tex):
    levels = []
    for s in range(SHADES):
        f = 1 - s / SHADES * 0.92
        t = tex.copy()
        t.fill((int(255 * f),) * 3, special_flags=pygame.BLEND_RGB_MULT)
        t.fill(tuple(int(c * (1 - f)) for c in FOG), special_flags=pygame.BLEND_RGB_ADD)
        levels.append([t.subsurface((x, 0, 1, TEX_H)) for x in range(TEX)])
    return levels


def make_backdrop(indoor):
    """Tall enough to look far up and down. The horizon is the middle."""
    h = VIEW_H + PITCH_MAX * 2 + 40
    bd = pygame.Surface((VIEW_W, h))
    mid = h // 2
    if indoor:
        for y in range(mid):
            t = y / mid
            bd.fill(mix((22, 20, 20), (44, 40, 38), t), (0, y, VIEW_W, 1))
        for y in range(mid, h):
            t = (y - mid) / (h - mid)
            bd.fill(mix((40, 30, 24), (92, 66, 44), t ** 0.7), (0, y, VIEW_W, 1))
    else:
        for y in range(mid):
            t = (y / mid) ** 2
            bd.fill(mix((3, 4, 12), mix(FOG, (60, 36, 40), 0.35), t), (0, y, VIEW_W, 1))
        rng = random.Random(7)
        for _ in range(150):
            bd.fill((200, 200, 220), (rng.randrange(VIEW_W), rng.randrange(int(mid * 0.8)), 1, 1))
        for y in range(mid, h):
            t = (y - mid) / (h - mid)
            bd.fill(mix(FOG, (50, 50, 58), t ** 0.8), (0, y, VIEW_W, 1))
    return bd, mid


def make_zombie_frames(kind):
    t = ZOMBIE_TYPES[kind]
    skin, shirt, bw = t["skin"], t["shirt"], t["body"]
    rng = random.Random(kind)
    frames = []
    for step in (0, 1):
        s = pygame.Surface((64, 128), pygame.SRCALPHA)
        cx = 32
        pants = (40, 40, 50)
        lift_l, lift_r = (6, 0) if step == 0 else (0, 6)
        s.fill(pants, (cx - bw // 2 + 2, 80, bw // 2 - 3, 46 - lift_l))
        s.fill(pants, (cx + 1, 80, bw // 2 - 3, 46 - lift_r))
        s.fill((25, 22, 20), (cx - bw // 2, 122 - lift_l, bw // 2, 6))
        s.fill((25, 22, 20), (cx, 122 - lift_r, bw // 2, 6))
        if kind == "boomer":
            pygame.draw.ellipse(s, skin, (cx - bw // 2 - 4, 38, bw + 8, 50))
            for _ in range(6):
                pygame.draw.circle(s, (240, 200, 90),
                                   (cx + rng.randint(-14, 14), 50 + rng.randint(0, 30)),
                                   rng.randint(3, 5))
        else:
            s.fill(shirt, (cx - bw // 2, 40, bw, 44))
            for _ in range(4):
                pygame.draw.circle(s, (90, 20, 20), (cx + rng.randint(-bw // 3, bw // 3),
                                                     50 + rng.randint(0, 28)), rng.randint(2, 5))
        al, ar = 42 + (4 if step else 0), 42 + (0 if step else 4)
        s.fill(shirt, (cx - bw // 2 - 9, al, 10, 24))
        s.fill(shirt, (cx + bw // 2 - 1, ar, 10, 24))
        pygame.draw.circle(s, skin, (cx - bw // 2 - 4, al + 26), 6)
        pygame.draw.circle(s, skin, (cx + bw // 2 + 4, ar + 26), 6)
        head_r = 14 if kind == "brute" else (11 if kind == "runner" else 12)
        hy = 26 + (1 if step else 0)
        pygame.draw.circle(s, skin, (cx, hy), head_r)
        pygame.draw.circle(s, (255, 40, 30), (cx - 5, hy - 2), 3)
        pygame.draw.circle(s, (255, 40, 30), (cx + 5, hy - 2), 3)
        s.fill((40, 10, 10), (cx - 5, hy + 5, 10, 4))
        frames.append(s)
    flash = frames[0].copy()
    flash.fill((255, 255, 255), special_flags=pygame.BLEND_RGB_MAX)
    frozen = []
    for f in frames:
        c = f.copy()
        c.fill((140, 190, 255), special_flags=pygame.BLEND_RGB_MULT)
        c.fill((30, 50, 90), special_flags=pygame.BLEND_RGB_ADD)
        frozen.append(c)
    dead = frames[0].copy()
    dead.fill((150, 60, 50), special_flags=pygame.BLEND_RGB_MULT)
    return {"walk": frames, "flash": flash, "frozen": frozen, "dead": dead}


def make_player_frames(color):
    frames = []
    for step in (0, 1):
        s = pygame.Surface((64, 128), pygame.SRCALPHA)
        cx = 32
        jeans = (50, 60, 90)
        ll, lr = (5, 0) if step == 0 else (0, 5)
        s.fill(jeans, (cx - 11, 80, 10, 44 - ll))
        s.fill(jeans, (cx + 1, 80, 10, 44 - lr))
        s.fill((30, 24, 20), (cx - 12, 120 - ll, 12, 6))
        s.fill((30, 24, 20), (cx, 120 - lr, 12, 6))
        pygame.draw.rect(s, color, (cx - 14, 40, 28, 44), border_radius=6)
        s.fill(mix(color, (0, 0, 0), 0.4), (cx - 1, 42, 2, 40))
        s.fill(color, (cx - 22, 46, 9, 26))
        s.fill(color, (cx + 13, 46, 9, 26))
        s.fill((30, 30, 34), (cx + 4, 64, 22, 6))
        pygame.draw.circle(s, (200, 160, 130), (cx, 26), 12)
        pygame.draw.circle(s, (40, 30, 24), (cx, 20), 12, draw_top_left=True, draw_top_right=True)
        s.fill((30, 30, 30), (cx - 6, 24, 4, 3))
        s.fill((30, 30, 30), (cx + 2, 24, 4, 3))
        frames.append(s)
    down = pygame.transform.rotate(frames[0], 90)
    return {"walk": frames, "down": down}


def make_glow(color, size, label=None):
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    for r in range(c, 0, -2):
        a = int(255 * (1 - r / c) ** 0.6)
        pygame.draw.circle(s, (*color, a), (c, c), r)
    if label:
        draw_text(s, label, hud_font, max(10, size // (2 + len(label) // 2)),
                  (255, 255, 255), shadow=False, center=(c, c))
    return s


def make_scope():
    s = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    s.fill((0, 0, 0, 255))
    pygame.draw.circle(s, (0, 0, 0, 0), (WIDTH // 2, HEIGHT // 2), 330)
    pygame.draw.circle(s, (0, 0, 0, 255), (WIDTH // 2, HEIGHT // 2), 332, 6)
    pygame.draw.line(s, (0, 0, 0, 255), (WIDTH // 2 - 330, HEIGHT // 2), (WIDTH // 2 + 330, HEIGHT // 2), 2)
    pygame.draw.line(s, (0, 0, 0, 255), (WIDTH // 2, HEIGHT // 2 - 330), (WIDTH // 2, HEIGHT // 2 + 330), 2)
    return s


# ================================================================ networking

class Conn:
    """Sends and receives one JSON message per line over a TCP socket."""

    def __init__(self, sock):
        sock.setblocking(False)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        self.sock = sock
        self.inbuf = b""
        self.outbuf = b""
        self.alive = True

    def send(self, obj):
        if self.alive:
            self.outbuf += (json.dumps(obj, separators=(",", ":")) + "\n").encode()

    def pump(self):
        msgs = []
        if not self.alive:
            return msgs
        try:
            while self.outbuf:
                n = self.sock.send(self.outbuf)
                if n <= 0:
                    break
                self.outbuf = self.outbuf[n:]
        except (BlockingIOError, InterruptedError):
            pass
        except OSError:
            self.alive = False
        try:
            while True:
                data = self.sock.recv(65536)
                if not data:
                    self.alive = False
                    break
                self.inbuf += data
        except (BlockingIOError, InterruptedError):
            pass
        except OSError:
            self.alive = False
        while b"\n" in self.inbuf:
            line, self.inbuf = self.inbuf.split(b"\n", 1)
            try:
                msgs.append(json.loads(line))
            except ValueError:
                pass
        return msgs

    def close(self):
        self.alive = False
        try:
            self.sock.close()
        except OSError:
            pass


# ================================================================ host simulation

@dataclass
class SimPlayer:
    pid: int
    name: str
    x: float
    y: float
    z: float = 0.0
    a: float = 0.0
    hp: float = 100
    state: int = ALIVE
    down_t: float = 0
    revive: float = 0
    reviving: bool = False
    weapon: str = "pistol"
    kills: int = 0
    downs: int = 0
    radius: float = 0.25


@dataclass
class SimZombie:
    zid: int
    kind: str
    x: float
    y: float
    radius: float
    speed: float
    hp: float
    max_hp: float
    damage: float
    points: int
    height: float
    attack_cd: float = 0
    anim: float = 0
    hit_flash: float = 0
    dying: float = 0
    dead: bool = False


@dataclass
class SimPickup:
    pkid: int
    kind: str
    x: float
    y: float
    life: float = 20.0


@dataclass
class Rocket:
    owner: int
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    life: float = 4.0
    smoke: float = 0


class Server:
    """Runs on the host's computer only. It owns the zombies, the waves,
    everyone's health and the pickups, and tells every player what is
    happening about 20 times a second."""

    def __init__(self, world):
        self.world = world
        self.players = {}
        self.conns = {}
        self.pending = []
        self.events = {}
        self.fx = {}
        self.lsock = None
        self.snap_timer = 0
        self.next_id = 1
        self.state = "lobby"
        self.reset_world()

    # ----- network

    def listen(self):
        self.lsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.lsock.bind(("", PORT))
        self.lsock.listen(8)
        self.lsock.setblocking(False)

    def close(self):
        for conn in list(self.conns.values()) + self.pending:
            conn.close()
        if self.lsock:
            self.lsock.close()

    def free_pid(self):
        for pid in range(MAX_PLAYERS):
            if pid not in self.players:
                return pid
        return None

    def add_player(self, name):
        pid = self.free_pid()
        if pid is None:
            return None
        sx, sy = SPAWNS[pid]
        self.players[pid] = SimPlayer(pid, name[:14] or f"Player{pid + 1}", sx, sy)
        self.events[pid] = []
        self.fx[pid] = []
        self.broadcast_msg(f"{self.players[pid].name} joined", (150, 220, 255))
        if self.state != "lobby":
            self.events[pid].append({"t": "ev", "k": "reset", "x": sx, "y": sy})
        return pid

    def remove_player(self, pid):
        p = self.players.pop(pid, None)
        self.events.pop(pid, None)
        self.fx.pop(pid, None)
        conn = self.conns.pop(pid, None)
        if conn:
            conn.close()
        if p:
            self.broadcast_msg(f"{p.name} left", (200, 200, 200))

    def net_pump(self, dt):
        if not self.lsock:
            return
        while True:
            try:
                sock, _ = self.lsock.accept()
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                break
            self.pending.append(Conn(sock))
        for conn in self.pending[:]:
            for m in conn.pump():
                if m.get("t") == "hello":
                    pid = self.add_player(str(m.get("name", "")))
                    if pid is None:
                        conn.send({"t": "full"})
                        conn.pump()
                        conn.close()
                    else:
                        self.conns[pid] = conn
                        conn.send({"t": "welcome", "id": pid})
                    break
            if conn in self.pending and (conn.alive is False or conn in self.conns.values()):
                self.pending.remove(conn)
        for pid, conn in list(self.conns.items()):
            for m in conn.pump():
                self.handle(pid, m)
            if not conn.alive:
                self.remove_player(pid)
        self.snap_timer -= dt
        send_snap = self.snap_timer <= 0
        if send_snap:
            self.snap_timer = 0.05
            base = self.snapshot_base()
        for pid, conn in self.conns.items():
            for ev in self.events.get(pid, []):
                conn.send(ev)
            self.events[pid] = []
            if send_snap and len(conn.outbuf) < 400000:
                snap = dict(base)
                snap["fx"] = self.fx.get(pid, [])
                self.fx[pid] = []
                conn.send(snap)
            conn.pump()

    # ----- messages

    def handle(self, pid, m):
        p = self.players.get(pid)
        if not p:
            return
        t = m.get("t")
        if t == "in":
            if p.state != DEAD:
                p.x, p.y, p.z, p.a = float(m["x"]), float(m["y"]), float(m["z"]), float(m["a"])
            p.reviving = bool(m.get("rev")) and p.state == ALIVE
            if m.get("w") in WEAPONS:
                p.weapon = m["w"]
        elif t == "shot" and p.state == ALIVE and self.state == "playing":
            self.fire(p, m)
        elif t == "ab" and p.state == ALIVE and self.state == "playing":
            if m.get("k") == "freeze" and self.freeze_cd <= 0:
                self.frozen = FREEZE_TIME
                self.freeze_cd = FREEZE_COOLDOWN
                self.broadcast_msg(f"{p.name} FROZE THE HORDE", (150, 210, 255))
            elif m.get("k") == "decoy":
                self.decoys.append([float(m["x"]), float(m["y"]), DECOY_TIME])
                self.flow_timer = 0

    def broadcast_msg(self, text, color):
        for pid in self.players:
            self.events[pid].append({"t": "ev", "k": "msg", "text": text, "c": list(color)})

    def event(self, pid, ev):
        if pid in self.events:
            ev["t"] = "ev"
            self.events[pid].append(ev)

    def add_fx(self, kind, x, y, lift, size, life):
        item = [kind, r2(x), r2(y), r2(lift), r2(size), r2(life)]
        for pid in self.fx:
            self.fx[pid].append(item)

    # ----- game flow

    def reset_world(self):
        self.zombies, self.pickups, self.rockets, self.decoys = [], [], [], []
        self.score = self.wave = 0
        self.combo = 0
        self.combo_timer = 0
        self.to_spawn, self.spawn_timer = [], 0
        self.banner = 0
        self.frozen = self.freeze_cd = 0
        self.flows = {}
        self.flow_timer = 0
        self.next_zid = 1
        self.next_pkid = 1

    def start_game(self):
        self.reset_world()
        self.state = "playing"
        for pid, p in self.players.items():
            sx, sy = SPAWNS[pid]
            p.x, p.y, p.z = sx, sy, 0
            p.hp, p.state, p.down_t, p.revive = 100, ALIVE, 0, 0
            p.kills = p.downs = 0
            p.weapon = "pistol"
            self.event(pid, {"k": "reset", "x": sx, "y": sy})
        self.next_wave()

    def next_wave(self):
        self.wave += 1
        n = max(1, len(self.players))
        count = int((5 + self.wave * 3) * (1 + 0.5 * (n - 1)))
        kinds = []
        for _ in range(count):
            r = random.random()
            if self.wave >= 3 and r < 0.07 + 0.01 * self.wave:
                kinds.append("brute")
            elif self.wave >= 4 and r < 0.28:
                kinds.append("boomer")
            elif self.wave >= 2 and r < 0.50:
                kinds.append("runner")
            else:
                kinds.append("walker")
        self.to_spawn = kinds
        self.spawn_timer = 3.0
        self.banner = 3.0
        self.place_weapon_crates()

    def place_weapon_crates(self):
        """One gun crate inside each building that doesn't already have one."""
        guns = ["w_shotgun"] * 3 + ["w_rifle"] * 3 + ["w_sniper"] * 2 + ["w_rocket"]
        for cells in self.world.interiors:
            has = any(pk.kind.startswith("w_") and (int(pk.x), int(pk.y)) in cells
                      for pk in self.pickups)
            if not has and random.random() < 0.75:
                x, y = random.choice(cells)
                self.pickups.append(SimPickup(self.next_pkid, random.choice(guns),
                                              x + 0.5, y + 0.5, life=1e9))
                self.next_pkid += 1

    def multiplier(self):
        return min(8, 1 + self.combo // 5)

    def living_players(self):
        return [p for p in self.players.values() if p.state == ALIVE]

    def spawn_zombie(self, kind):
        living = self.living_players()
        for _ in range(40):
            x, y = random.choice(self.world.outdoor_cells)
            if all(math.hypot(x + 0.5 - p.x, y + 0.5 - p.y) > 9 for p in living):
                break
        t = ZOMBIE_TYPES[kind]
        scale = 1 + 0.04 * (self.wave - 1)
        hp = t["hp"] + (0 if kind == "runner" else (self.wave - 1) // 4)
        self.zombies.append(SimZombie(
            self.next_zid, kind, x + 0.5, y + 0.5, t["radius"],
            t["speed"] * scale * random.uniform(0.85, 1.15), hp, hp,
            t["damage"], t["points"], t["height"], anim=random.uniform(0, 6)))
        self.next_zid += 1

    # ----- combat

    def fire(self, p, m):
        w = m.get("w")
        if w not in WEAPONS:
            return
        spec = WEAPONS[w]
        ox, oy = float(m["x"]), float(m["y"])
        eye = float(m["e"])
        angle = float(m["a"])
        slope = float(m["s"])
        if w == "rocket":
            dx, dy = math.cos(angle), math.sin(angle)
            length = math.sqrt(1 + slope * slope)
            self.rockets.append(Rocket(p.pid, ox + dx * 0.4, oy + dy * 0.4, eye - 0.1,
                                       dx / length * ROCKET_SPEED, dy / length * ROCKET_SPEED,
                                       slope / length * ROCKET_SPEED))
            return
        spread = spec["spread"]
        if w == "sniper" and not m.get("zm"):
            spread = 0.05
        any_hit = head_any = False
        for _ in range(spec["pellets"]):
            a = angle + random.uniform(-spread, spread)
            s = slope + random.uniform(-spread, spread)
            dx, dy = math.cos(a), math.sin(a)
            wall = self.world.ray_distance(ox, oy, dx, dy)
            hits = []
            for z in self.zombies:
                if z.dead:
                    continue
                rx, ry = z.x - ox, z.y - oy
                along = rx * dx + ry * dy
                if along <= 0 or along >= wall:
                    continue
                if abs(rx * dy - ry * dx) > z.radius * 1.15:
                    continue
                h = eye + s * along
                if 0 <= h <= z.height:
                    hits.append((along, z, h))
            hits.sort(key=lambda item: item[0])
            hits = hits[:spec["pierce"]]
            for along, z, h in hits:
                head = h > z.height * 0.78
                dmg = spec["dmg"] * (2 if head else 1)
                if w == "shotgun":
                    dmg *= clamp(1.4 - along / 8, 0.3, 1.4)
                self.damage_zombie(z, dmg, p.pid, dx, dy)
                self.add_fx("goo", z.x - dx * 0.3, z.y - dy * 0.3, h, 0.45, 0.25)
                any_hit = True
                head_any = head_any or head
            if not hits:
                h = eye + s * wall
                if h < 0:
                    d = -eye / s if s < 0 else wall
                    self.add_fx("spark", ox + dx * d, oy + dy * d, 0.05, 0.25, 0.15)
                elif h < WALL_H:
                    self.add_fx("spark", ox + dx * (wall - 0.05), oy + dy * (wall - 0.05),
                                h, 0.25, 0.15)
        if any_hit:
            self.event(p.pid, {"k": "hit", "head": head_any})

    def damage_zombie(self, z, dmg, pid, dx=0.0, dy=0.0):
        if z.dead:
            return
        z.hp -= dmg
        z.hit_flash = 0.08
        knock = 0.04 / z.radius
        self.world.slide(z, dx * knock, dy * knock, z.radius)
        if z.hp <= 0:
            self.kill(z, pid)

    def kill(self, z, pid):
        if z.dead:
            return
        z.dead = True
        z.dying = 0.6
        self.combo += 1
        self.combo_timer = 2.5
        pts = z.points * self.multiplier()
        self.score += pts
        if pid in self.players:
            self.players[pid].kills += 1
            self.event(pid, {"k": "kill", "pts": pts})
        self.add_fx("goo", z.x, z.y, z.height * 0.5, 1.0, 0.4)
        r = random.random()
        if r < 0.08:
            self.pickups.append(SimPickup(self.next_pkid, "health", z.x, z.y))
            self.next_pkid += 1
        elif r < 0.20:
            self.pickups.append(SimPickup(self.next_pkid, "ammo", z.x, z.y))
            self.next_pkid += 1
        if z.kind == "boomer":
            self.explode(z.x, z.y, BOOMER_RADIUS, 6, pid, hurts_players=True)

    def explode(self, x, y, radius, dmg, pid, hurts_players):
        self.add_fx("explosion", x, y, 0.0, radius * 1.1, 0.5)
        for z in self.zombies:
            if not z.dead:
                d = math.hypot(z.x - x, z.y - y)
                if d < radius + z.radius:
                    self.damage_zombie(z, dmg * (1 - 0.5 * d / (radius + z.radius)), pid)
        if hurts_players:
            for p in self.living_players():
                d = math.hypot(p.x - x, p.y - y)
                if d < radius and p.z < 1.0:
                    self.hurt(p, 35 * (1 - 0.5 * d / radius), x, y)

    def hurt(self, p, amount, sx, sy):
        if p.state != ALIVE:
            return
        p.hp -= amount
        self.combo = 0
        self.event(p.pid, {"k": "hurt", "sx": r2(sx), "sy": r2(sy)})
        if p.hp <= 0:
            p.hp = 0
            p.state = DOWN
            p.down_t = BLEED_OUT
            p.revive = 0
            p.downs += 1
            self.broadcast_msg(f"{p.name} IS DOWN!", (255, 80, 80))

    # ----- flow fields (how zombies find their way around buildings)

    def flow_for(self, tx, ty):
        key = (int(tx), int(ty))
        if key not in self.flows:
            self.flows[key] = reachable_from(self.world.grid, (tx, ty))
        return self.flows[key]

    def next_waypoint(self, z, tx, ty):
        flow = self.flow_for(tx, ty)
        grid = self.world.grid
        cx, cy = int(z.x), int(z.y)
        d = flow[cy][cx]
        if d <= 1:
            return tx, ty
        best, best_d = None, d
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = cx + dx, cy + dy
                if grid[ny][nx]:
                    continue
                if dx and dy and (grid[cy][nx] or grid[ny][cx]):
                    continue
                nd = flow[ny][nx]
                if 0 <= nd < best_d:
                    best, best_d = (nx + 0.5, ny + 0.5), nd
        return best or (tx, ty)

    # ----- the main simulation step

    def update(self, dt):
        if self.state != "playing":
            return
        self.banner = max(0, self.banner - dt)
        self.frozen = max(0, self.frozen - dt)
        self.freeze_cd = max(0, self.freeze_cd - dt)
        if self.combo_timer > 0:
            self.combo_timer -= dt
            if self.combo_timer <= 0:
                self.combo = 0
        for dcy in self.decoys:
            dcy[2] -= dt
        self.decoys = [d for d in self.decoys if d[2] > 0]

        living = self.living_players()

        # Downed players bleed out unless someone revives them
        for p in self.players.values():
            if p.state != DOWN:
                continue
            p.down_t -= dt
            helper = any(o.reviving and o.pid != p.pid and
                         math.hypot(o.x - p.x, o.y - p.y) < REVIVE_RANGE for o in living)
            if helper:
                p.revive += dt
                if p.revive >= REVIVE_TIME:
                    p.state, p.hp, p.revive = ALIVE, 40, 0
                    self.broadcast_msg(f"{p.name} WAS REVIVED", (120, 255, 140))
            else:
                p.revive = max(0, p.revive - dt)
            if p.state == DOWN and p.down_t <= 0:
                p.state = DEAD
                self.broadcast_msg(f"{p.name} DIED", (200, 40, 40))

        if self.players and not self.living_players():
            self.state = "gameover"
            return

        # Spawning
        self.spawn_timer -= dt
        alive_z = sum(1 for z in self.zombies if not z.dead)
        if self.to_spawn and self.spawn_timer <= 0 and alive_z < 35:
            self.spawn_zombie(self.to_spawn.pop())
            self.spawn_timer = max(0.25, 1.3 - self.wave * 0.08) / (1 + 0.3 * (len(self.players) - 1))

        # Zombies chase the nearest decoy, or else the nearest living player
        self.flow_timer -= dt
        if self.flow_timer <= 0:
            self.flows = {}
            self.flow_timer = 0.3
        frozen = self.frozen > 0
        living = self.living_players()
        for z in self.zombies:
            z.hit_flash = max(0, z.hit_flash - dt)
            z.attack_cd = max(0, z.attack_cd - dt)
            if z.dead:
                z.dying -= dt
                continue
            if frozen or not living:
                continue
            if self.decoys:
                tx, ty, _ = min(self.decoys, key=lambda d: math.hypot(d[0] - z.x, d[1] - z.y))
            else:
                target = min(living, key=lambda p: math.hypot(p.x - z.x, p.y - z.y))
                tx, ty = target.x, target.y
            z.anim += dt * z.speed * 3
            wx, wy = self.next_waypoint(z, tx, ty)
            dx, dy = wx - z.x, wy - z.y
            d = math.hypot(dx, dy)
            if d > 0.05:
                step = min(z.speed * dt, d)
                self.world.slide(z, dx / d * step, dy / d * step, z.radius)
        live_z = [z for z in self.zombies if not z.dead]
        for i in range(len(live_z)):
            a = live_z[i]
            for j in range(i + 1, len(live_z)):
                b = live_z[j]
                dx, dy = b.x - a.x, b.y - a.y
                d = math.hypot(dx, dy)
                m = a.radius + b.radius
                if 0 < d < m:
                    push = (m - d) / 2
                    self.world.slide(a, -dx / d * push, -dy / d * push, a.radius)
                    self.world.slide(b, dx / d * push, dy / d * push, b.radius)

        # Zombie attacks (you can jump over their swings)
        if not frozen:
            for z in live_z:
                if z.dead:
                    continue
                for p in self.living_players():
                    if p.z > 0.6 or math.hypot(p.x - z.x, p.y - z.y) > z.radius + p.radius + 0.15:
                        continue
                    if z.kind == "boomer":
                        self.kill(z, -1)
                        break
                    if z.attack_cd <= 0:
                        z.attack_cd = 0.9
                        self.hurt(p, z.damage, z.x, z.y)
                        break
        self.zombies = [z for z in self.zombies if not z.dead or z.dying > 0]

        # Rockets
        for rk in self.rockets:
            rk.x += rk.vx * dt
            rk.y += rk.vy * dt
            rk.z += rk.vz * dt
            rk.life -= dt
            rk.smoke -= dt
            if rk.smoke <= 0:
                rk.smoke = 0.04
                self.add_fx("smoke", rk.x, rk.y, rk.z, 0.35, 0.5)
            boom = self.world.is_wall(rk.x, rk.y) or rk.z <= 0 or rk.z >= WALL_H + 2 or rk.life <= 0
            if not boom:
                for z in self.zombies:
                    if not z.dead and math.hypot(z.x - rk.x, z.y - rk.y) < z.radius + 0.15 and rk.z < z.height:
                        boom = True
                        break
            if boom:
                rk.life = 0
                bx, by = rk.x - rk.vx * dt, rk.y - rk.vy * dt
                self.explode(bx, by, ROCKET_RADIUS, WEAPONS["rocket"]["dmg"], rk.owner,
                             hurts_players=False)
        self.rockets = [rk for rk in self.rockets if rk.life > 0]

        # Pickups
        for pk in self.pickups:
            pk.life -= dt
            for p in self.living_players():
                if math.hypot(pk.x - p.x, pk.y - p.y) > 0.6 or pk.life <= 0:
                    continue
                if pk.kind == "health":
                    if p.hp >= 100:
                        continue
                    p.hp = min(100, p.hp + 35)
                    self.event(p.pid, {"k": "text", "text": "+HEALTH", "c": [255, 110, 110]})
                elif pk.kind == "ammo":
                    self.event(p.pid, {"k": "ammo"})
                else:
                    self.event(p.pid, {"k": "give", "w": pk.kind[2:]})
                pk.life = 0
        self.pickups = [pk for pk in self.pickups if pk.life > 0]

        # Wave cleared?
        if not self.to_spawn and not self.zombies:
            bonus = 500 * self.wave
            self.score += bonus
            self.broadcast_msg(f"WAVE {self.wave} CLEARED  +{bonus}", (120, 255, 140))
            for pid, p in self.players.items():
                if p.state == DEAD:
                    sx, sy = SPAWNS[pid]
                    p.x, p.y, p.z = sx, sy, 0
                    self.event(pid, {"k": "respawn", "x": sx, "y": sy})
                if p.state != ALIVE:
                    p.state, p.hp, p.revive = ALIVE, 100, 0
                else:
                    p.hp = min(100, p.hp + 20)
            self.next_wave()

    def snapshot_base(self):
        left = sum(1 for z in self.zombies if not z.dead) + len(self.to_spawn)
        return {
            "t": "s", "st": self.state, "w": self.wave, "bn": r2(self.banner),
            "left": left, "sc": self.score, "mu": self.multiplier(),
            "fz": r2(self.frozen), "fcd": r2(self.freeze_cd, 1),
            "p": [[p.pid, p.name, r2(p.x), r2(p.y), r2(p.z), r2(p.a), int(p.hp), p.state,
                   r2(p.down_t, 1), r2(p.revive), p.weapon, p.kills, p.downs]
                  for p in self.players.values()],
            "z": [[z.zid, KINDS.index(z.kind), r2(z.x), r2(z.y), r2(z.hp, 1), z.max_hp,
                   1 if z.hit_flash > 0 else 0, r2(z.dying) if z.dead else 0, r2(z.anim, 1)]
                  for z in self.zombies],
            "k": [[pk.pkid, pk.kind, r2(pk.x), r2(pk.y)] for pk in self.pickups],
            "r": [[r2(rk.x), r2(rk.y), r2(rk.z)] for rk in self.rockets],
            "d": [[r2(d[0]), r2(d[1]), r2(d[2], 1)] for d in self.decoys],
        }


class LocalLink:
    """How the host's own player talks to the server (no network needed)."""

    def __init__(self, server, pid):
        self.server = server
        self.pid = pid
        self.alive = True

    def send(self, m):
        self.server.handle(self.pid, m)

    def poll(self):
        evs = self.server.events.get(self.pid, [])
        self.server.events[self.pid] = []
        snap = self.server.snapshot_base()
        snap["fx"] = self.server.fx.get(self.pid, [])
        self.server.fx[self.pid] = []
        return evs + [snap]


class NetLink:
    def __init__(self, ip, name):
        sock = socket.create_connection((ip, PORT), timeout=6)
        self.conn = Conn(sock)
        self.conn.send({"t": "hello", "name": name})

    @property
    def alive(self):
        return self.conn.alive

    def send(self, m):
        self.conn.send(m)

    def poll(self):
        msgs = self.conn.pump()
        return msgs


# ================================================================ each player's game

@dataclass
class Effect:
    x: float
    y: float
    kind: str
    life: float
    max_life: float
    size: float
    lift: float


class Client:
    def __init__(self):
        self.world = WorldMap()
        rng = random.Random(99)
        self.columns = {k: shaded_columns(make_texture(k, rng)) for k in range(1, 8)}
        self.backdrops = {False: make_backdrop(False), True: make_backdrop(True)}
        self.zombie_art = [make_zombie_frames(k) for k in KINDS]
        self.player_art = [make_player_frames(c) for c in PLAYER_COLORS]
        self.pickup_art = {k: make_glow(c, 48, label) for k, (c, label) in PICKUP_STYLE.items()}
        self.decoy_art = make_glow((255, 80, 30), 48)
        self.rocket_art = make_glow((255, 200, 90), 32)
        self.effect_art = {
            "spark": make_glow((255, 220, 120), 32),
            "goo": make_glow((90, 200, 60), 48),
            "explosion": make_glow((255, 150, 40), 96),
            "smoke": make_glow((120, 120, 120), 48),
        }
        self.scope = make_scope()
        self.view = pygame.Surface((VIEW_W, VIEW_H))
        self.overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.zbuf = [0.0] * NUM_RAYS
        self.minimap = self.make_minimap()
        self.radar_r = 85
        self.radar_mask = pygame.Surface((self.radar_r * 2, self.radar_r * 2), pygame.SRCALPHA)
        self.radar_mask.fill((0, 0, 0, 0))
        pygame.draw.circle(self.radar_mask, (255, 255, 255, 255), (self.radar_r, self.radar_r),
                           self.radar_r)
        self.rain = [[random.uniform(0, WIDTH), random.uniform(0, HEIGHT),
                      random.uniform(700, 1000)] for _ in range(160)]
        self.settings = load_settings()
        self.name = self.settings.get("name", "")
        self.ip = self.settings.get("ip", "")
        self.mode = "name"
        self.error = ""
        self.server = None
        self.link = None
        self.pid = None
        self.menu_open = False
        self.title_angle = 0.0
        self.title_time = 0.0
        self.lightning, self.lightning_timer = 0, random.uniform(10, 25)
        self.reset_local(*CENTER)

    def make_minimap(self):
        mm = pygame.Surface((MAP_W * 6, MAP_H * 6))
        mm.fill((44, 48, 58))
        colors = {1: (20, 20, 24), 2: (110, 80, 70), 3: (100, 102, 110), 4: (60, 100, 120),
                  5: (110, 90, 130), 6: (40, 90, 45), 7: (80, 70, 60)}
        for y in range(MAP_H):
            for x in range(MAP_W):
                tile = self.world.grid[y][x]
                if tile:
                    mm.fill(colors[tile], (x * 6, y * 6, 6, 6))
                elif self.world.indoor[y][x]:
                    mm.fill((70, 60, 52), (x * 6, y * 6, 6, 6))
        return mm

    def reset_local(self, x, y):
        self.x, self.y, self.z, self.vz = x, y, 0.0, 0.0
        self.angle = -math.pi / 2
        self.pitch = 0.0
        self.radius = 0.25
        self.owned = ["pistol"]
        self.ammo = {"pistol": [WEAPONS["pistol"]["mag"], WEAPONS["pistol"]["start"]]}
        self.weapon = "pistol"
        self.fire_timer = self.reload_timer = 0
        self.dash_timer = self.dash_cd = 0
        self.dash_dir = (1.0, 0.0)
        self.decoy_cd = 0
        self.bob = self.recoil = self.flash = 0
        self.hurt_flash = self.shake = self.hitmarker = 0
        self.zoomed = False
        self.trigger = False
        self.hp, self.pstate, self.down_t, self.revive_prog = 100, ALIVE, 0, 0
        self.snap = None
        self.smooth = {}
        self.anim = {}
        self.effects = []
        self.texts = []
        self.feed = []
        self.input_timer = 0
        self.prev_state = None

    # ----- starting a game

    def start_host(self):
        self.server = Server(self.world)
        try:
            self.server.listen()
        except OSError as e:
            self.error = f"Couldn't host on port {PORT}: {e}"
            self.server = None
            self.mode = "choose"
            return
        self.pid = self.server.add_player(self.name)
        self.link = LocalLink(self.server, self.pid)
        self.my_ips = local_ips()
        self.mode = "lobby"

    def start_join(self):
        try:
            self.link = NetLink(self.ip, self.name)
        except OSError as e:
            self.error = f"Couldn't connect to {self.ip}: {e}"
            self.mode = "ip"
            return
        self.mode = "lobby"

    def leave(self):
        if self.server:
            self.server.close()
        elif self.link:
            self.link.conn.close()
        pygame.quit()
        raise SystemExit

    # ----- events

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            self.leave()
        if self.mode in ("name", "ip") and event.type == pygame.KEYDOWN:
            field = "name" if self.mode == "name" else "ip"
            value = getattr(self, field)
            if event.key == pygame.K_BACKSPACE:
                value = value[:-1]
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if value.strip():
                    setattr(self, field, value.strip())
                    self.settings[field] = value.strip()
                    save_settings(self.settings)
                    if self.mode == "name":
                        self.mode = "choose"
                    else:
                        self.mode = "connecting"
                        self.error = ""
                return
            elif event.key == pygame.K_ESCAPE:
                if self.mode == "ip":
                    self.mode = "choose"
                else:
                    self.leave()
                return
            elif event.unicode and event.unicode.isprintable() and len(value) < 40:
                value += event.unicode
            setattr(self, field, value)
            return
        if self.mode == "choose" and event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_1, pygame.K_h):
                self.error = ""
                self.start_host()
            elif event.key in (pygame.K_2, pygame.K_j):
                self.error = ""
                self.mode = "ip"
            elif event.key == pygame.K_ESCAPE:
                self.mode = "name"
            return
        if self.mode == "disconnected" and event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.leave()
            return
        if self.mode != "lobby":
            return
        st = self.snap["st"] if self.snap else "lobby"
        if event.type == pygame.KEYDOWN:
            if st in ("lobby", "gameover"):
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self.server:
                    self.server.start_game()
                elif event.key == pygame.K_ESCAPE:
                    self.leave()
                return
            if event.key == pygame.K_ESCAPE:
                self.menu_open = not self.menu_open
                capture_mouse(not self.menu_open)
                return
            if self.menu_open:
                if event.key == pygame.K_l:
                    self.leave()
                return
            if self.pstate != ALIVE:
                return
            if event.key == pygame.K_r:
                self.start_reload()
            elif event.key == pygame.K_SPACE and self.z <= 0:
                self.vz = JUMP_SPEED
            elif event.key in (pygame.K_LSHIFT, pygame.K_RSHIFT):
                self.dash()
            elif event.key == pygame.K_f:
                self.link.send({"t": "ab", "k": "freeze"})
            elif event.key == pygame.K_q:
                self.throw_decoy()
            elif pygame.K_1 <= event.key <= pygame.K_5:
                w = WEAPON_ORDER[event.key - pygame.K_1]
                if w in self.owned:
                    self.switch(w)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.trigger = True
        elif event.type == pygame.MOUSEWHEEL and self.pstate == ALIVE and st == "playing":
            idx = self.owned.index(self.weapon)
            self.switch(self.owned[(idx - event.y) % len(self.owned)])

    # ----- actions

    def switch(self, w):
        if w != self.weapon:
            self.weapon = w
            self.reload_timer = 0
            self.fire_timer = 0.25

    def start_reload(self):
        mag, reserve = self.ammo[self.weapon]
        if self.reload_timer <= 0 and mag < WEAPONS[self.weapon]["mag"] and reserve > 0:
            self.reload_timer = WEAPONS[self.weapon]["reload"]

    def dash(self):
        if self.dash_cd > 0:
            return
        mx, my = self.move_input()
        if mx == 0 and my == 0:
            mx, my = math.cos(self.angle), math.sin(self.angle)
        length = math.hypot(mx, my)
        self.dash_dir = (mx / length, my / length)
        self.dash_timer = DASH_TIME
        self.dash_cd = DASH_COOLDOWN

    def throw_decoy(self):
        if self.decoy_cd > 0:
            return
        dx, dy = math.cos(self.angle), math.sin(self.angle)
        d = clamp(self.world.ray_distance(self.x, self.y, dx, dy) - 0.4, 0.3, 5.0)
        self.link.send({"t": "ab", "k": "decoy", "x": r2(self.x + dx * d), "y": r2(self.y + dy * d)})
        self.decoy_cd = DECOY_COOLDOWN

    def zoom_factor(self):
        return SNIPER_ZOOM if self.zoomed else 1.0

    def shoot(self):
        spec = WEAPONS[self.weapon]
        self.ammo[self.weapon][0] -= 1
        self.fire_timer = spec["rate"]
        self.recoil = 1.0 if self.weapon != "sniper" else 1.6
        self.flash = 0.06
        self.shake = max(self.shake, {"shotgun": 7, "rocket": 8, "sniper": 6}.get(self.weapon, 3))
        proj = VIEW_H * self.zoom_factor()
        self.link.send({"t": "shot", "w": self.weapon, "x": r2(self.x, 3), "y": r2(self.y, 3),
                        "e": r2(self.eye(), 3), "a": r2(self.angle, 4),
                        "s": r2(self.pitch / proj, 4), "zm": self.zoomed})
        if self.ammo[self.weapon][0] == 0 and self.ammo[self.weapon][1] > 0:
            self.start_reload()

    def eye(self):
        if self.pstate == DOWN:
            return 0.15
        return 0.5 + self.z

    def move_input(self):
        keys = pygame.key.get_pressed()
        fwd = int(keys[pygame.K_w] or keys[pygame.K_UP]) - int(keys[pygame.K_s] or keys[pygame.K_DOWN])
        side = int(keys[pygame.K_d]) - int(keys[pygame.K_a])
        dx, dy = math.cos(self.angle), math.sin(self.angle)
        return dx * fwd - dy * side, dy * fwd + dx * side

    def add_text(self, text, color, size=26, dy=0):
        self.texts.append([WIDTH / 2 + random.randint(-30, 30), HEIGHT / 2 - 70 + dy,
                           text, tuple(color), 1.0, size])

    # ----- messages from the server

    def on_message(self, m):
        t = m.get("t")
        if t == "s":
            self.snap = m
            for kind, x, y, lift, size, life in m.get("fx", []):
                self.effects.append(Effect(x, y, kind, life, life, size, lift))
                if kind == "explosion":
                    d = math.hypot(x - self.x, y - self.y)
                    if d < 9:
                        self.shake = max(self.shake, 18 * (1 - d / 9))
            for p in m["p"]:
                if p[0] == self.pid:
                    self.hp, self.pstate, self.down_t, self.revive_prog = p[6], p[7], p[8], p[9]
        elif t == "welcome":
            self.pid = m["id"]
        elif t == "full":
            self.error = "That game is full (4 players max)."
            self.mode = "disconnected"
        elif t == "ev":
            k = m.get("k")
            if k == "msg":
                self.feed.append([m["text"], tuple(m["c"]), 4.0])
            elif k == "text":
                self.add_text(m["text"], m["c"], 28, 40)
            elif k == "hit":
                self.hitmarker = 0.15
                if m.get("head"):
                    self.add_text("HEADSHOT", (255, 80, 60), 30, -30)
            elif k == "kill":
                self.add_text(f"+{m['pts']}", (255, 240, 160))
            elif k == "hurt":
                self.hurt_flash = 0.4
                self.shake = max(self.shake, 10)
                d = math.hypot(self.x - m["sx"], self.y - m["sy"]) or 1
                self.world.slide(self, (self.x - m["sx"]) / d * 0.3,
                                 (self.y - m["sy"]) / d * 0.3, self.radius)
            elif k == "ammo":
                w = self.weapon
                self.ammo[w][1] += max(24, WEAPONS[w]["mag"] * 2)
                self.add_text("+AMMO", (255, 220, 90), 28, 40)
            elif k == "give":
                w = m["w"]
                if w in self.owned:
                    self.ammo[w][1] += WEAPONS[w]["mag"] * 2
                    self.add_text(f"+{WEAPONS[w]['name']} AMMO", (255, 220, 90), 28, 40)
                else:
                    self.owned.append(w)
                    self.owned.sort(key=WEAPON_ORDER.index)
                    self.ammo[w] = [WEAPONS[w]["mag"], WEAPONS[w]["start"]]
                    self.switch(w)
                    self.add_text(f"GOT {WEAPONS[w]['name']}!", (150, 220, 255), 34, 40)
            elif k == "respawn":
                self.x, self.y, self.z, self.vz = m["x"], m["y"], 0.0, 0.0
                self.add_text("RESPAWNED", (120, 255, 140), 34, 40)
            elif k == "reset":
                keep = (self.pid, self.feed, self.snap, self.smooth, self.prev_state)
                self.reset_local(m["x"], m["y"])
                self.pid, self.feed, self.snap, self.smooth, self.prev_state = keep

    # ----- update

    def update(self, dt):
        for drop in self.rain:
            drop[1] += drop[2] * dt
            drop[0] -= drop[2] * 0.15 * dt
            if drop[1] > HEIGHT:
                drop[1] -= HEIGHT + 30
                drop[0] = random.uniform(0, WIDTH + 150)
        self.lightning = max(0, self.lightning - dt)
        self.lightning_timer -= dt
        if self.lightning_timer <= 0:
            self.lightning = 0.18
            self.lightning_timer = random.uniform(12, 30)
        self.title_time += dt
        self.title_angle += 0.15 * dt

        if self.mode == "connecting":
            self.draw()
            pygame.display.flip()
            self.start_join()
            return
        if self.mode != "lobby":
            return
        if self.server:
            self.server.net_pump(dt)
            self.server.update(dt)
        for m in self.link.poll():
            self.on_message(m)
        if not self.link.alive:
            self.error = self.error or "Lost connection to the host."
            self.mode = "disconnected"
            capture_mouse(False)
            return
        if not self.snap:
            return
        st = self.snap["st"]
        if st != self.prev_state:
            if st == "playing":
                self.menu_open = False
                capture_mouse(True)
            else:
                capture_mouse(False)
            self.prev_state = st
        for f in self.feed:
            f[2] -= dt
        self.feed = [f for f in self.feed if f[2] > 0][-6:]
        if st != "playing":
            return
        self.update_playing(dt)

    def update_playing(self, dt):
        # Looking around (only while the mouse is captured)
        if not self.menu_open:
            rx, ry = pygame.mouse.get_rel()
            sens = MOUSE_SENS / (2.5 if self.zoomed else 1)
            self.angle += rx * sens
            self.pitch = clamp(self.pitch - ry * PITCH_SENS / (2.5 if self.zoomed else 1),
                               -PITCH_MAX, PITCH_MAX)
            keys = pygame.key.get_pressed()
            self.angle += (int(keys[pygame.K_RIGHT]) - int(keys[pygame.K_LEFT])) * TURN_SPEED * dt
        else:
            keys = pygame.key.get_pressed()

        alive = self.pstate == ALIVE
        # Moving
        if self.pstate != DEAD and not self.menu_open:
            speed = 3.4 if alive else 0.7
            if self.dash_timer > 0 and alive:
                self.dash_timer -= dt
                self.world.slide(self, self.dash_dir[0] * 11 * dt, self.dash_dir[1] * 11 * dt,
                                 self.radius)
            else:
                mx, my = self.move_input()
                if mx or my:
                    length = math.hypot(mx, my)
                    self.world.slide(self, mx / length * speed * dt, my / length * speed * dt,
                                     self.radius)
                    if self.z <= 0:
                        self.bob += dt * 10
        # Jumping
        if self.z > 0 or self.vz > 0:
            self.vz -= GRAVITY * dt
            self.z = max(0.0, self.z + self.vz * dt)
            if self.z <= 0:
                self.vz = 0.0
        if not alive:
            self.z, self.vz = 0.0, 0.0

        # Timers
        self.dash_cd = max(0, self.dash_cd - dt)
        self.decoy_cd = max(0, self.decoy_cd - dt)
        self.recoil = max(0, self.recoil - dt * 6)
        self.flash = max(0, self.flash - dt)
        self.hurt_flash = max(0, self.hurt_flash - dt)
        self.hitmarker = max(0, self.hitmarker - dt)
        self.shake = max(0, self.shake - 40 * dt)
        self.fire_timer -= dt

        # Shooting
        self.zoomed = (alive and self.weapon == "sniper" and not self.menu_open
                       and pygame.mouse.get_pressed()[2])
        if self.reload_timer > 0:
            self.reload_timer -= dt
            if self.reload_timer <= 0:
                mag, reserve = self.ammo[self.weapon]
                take = min(WEAPONS[self.weapon]["mag"] - mag, reserve)
                self.ammo[self.weapon] = [mag + take, reserve - take]
        spec = WEAPONS[self.weapon]
        held = pygame.mouse.get_pressed()[0] and not self.menu_open
        wants = (held if spec["auto"] else self.trigger) and alive
        self.trigger = False
        if wants and self.fire_timer <= 0:
            mag, reserve = self.ammo[self.weapon]
            if mag > 0 and self.reload_timer <= 0:
                self.shoot()
            elif mag == 0 and reserve == 0:
                self.fire_timer = 0.6
                self.add_text("OUT OF AMMO - SWITCH GUNS", (255, 80, 80), 22, 90)
            else:
                self.start_reload()

        # Tell the server where we are
        self.input_timer -= dt
        if self.input_timer <= 0:
            self.input_timer = 0 if self.server else 1 / 30
            self.link.send({"t": "in", "x": r2(self.x, 3), "y": r2(self.y, 3), "z": r2(self.z, 3),
                            "a": r2(self.angle, 3), "w": self.weapon,
                            "rev": bool(keys[pygame.K_e]) and not self.menu_open})

        # Smooth everyone else's movement between server updates
        k = 1.0 if self.server else min(1.0, dt * 15)
        seen = set()
        for z in self.snap["z"]:
            key = ("z", z[0])
            seen.add(key)
            s = self.smooth.setdefault(key, [z[2], z[3]])
            s[0] += (z[2] - s[0]) * k
            s[1] += (z[3] - s[1]) * k
        for p in self.snap["p"]:
            key = ("p", p[0])
            seen.add(key)
            s = self.smooth.setdefault(key, [p[2], p[3], p[4]])
            moved = math.hypot(p[2] - s[0], p[3] - s[1]) * k
            self.anim[p[0]] = self.anim.get(p[0], 0) + moved * 4
            s[0] += (p[2] - s[0]) * k
            s[1] += (p[3] - s[1]) * k
            s[2] += (p[4] - s[2]) * k
        for key in list(self.smooth):
            if key not in seen:
                del self.smooth[key]

        for e in self.effects:
            e.life -= dt
        self.effects = [e for e in self.effects if e.life > 0]
        for t in self.texts:
            t[1] -= 50 * dt
            t[4] -= dt
        self.texts = [t for t in self.texts if t[4] > 0]

    # ----- 3D rendering

    def render_view(self, title=False):
        view = self.view
        grid = self.world.grid
        indoor_map = self.world.indoor
        if title:
            px, py, angle, pitch, eye = CENTER[0], CENTER[1], self.title_angle, 0.0, 0.5
            zf = 1.0
        else:
            px, py, angle, pitch, eye = self.x, self.y, self.angle, self.pitch, self.eye()
            zf = self.zoom_factor()
        bob = math.sin(self.bob) * 3 if not title else 0
        horizon = VIEW_H / 2 + pitch + bob
        proj = VIEW_H * zf
        inside = indoor_map[int(py)][int(px)]
        backdrop, mid = self.backdrops[inside]
        view.blit(backdrop, (0, int(horizon - mid)))

        dirx, diry = math.cos(angle), math.sin(angle)
        plane = PLANE_LEN / zf
        plx, ply = -diry * plane, dirx * plane
        zbuf = self.zbuf
        ipx, ipy = int(px), int(py)
        wall_top_units = WALL_H - eye

        for i in range(NUM_RAYS):
            cam = 2 * (i + 0.5) / NUM_RAYS - 1
            rdx = dirx + plx * cam
            rdy = diry + ply * cam
            mx, my = ipx, ipy
            ddx = abs(1 / rdx) if rdx else 1e30
            ddy = abs(1 / rdy) if rdy else 1e30
            if rdx < 0:
                stepx, sdx = -1, (px - mx) * ddx
            else:
                stepx, sdx = 1, (mx + 1 - px) * ddx
            if rdy < 0:
                stepy, sdy = -1, (py - my) * ddy
            else:
                stepy, sdy = 1, (my + 1 - py) * ddy
            tile = side = 0
            prevx, prevy = mx, my
            for _ in range(100):
                prevx, prevy = mx, my
                if sdx < sdy:
                    sdx += ddx
                    mx += stepx
                    side = 0
                else:
                    sdy += ddy
                    my += stepy
                    side = 1
                tile = grid[my][mx]
                if tile:
                    break
            if not tile:
                zbuf[i] = 1e9
                continue
            perp = max((sdx - ddx) if side == 0 else (sdy - ddy), 0.02)
            zbuf[i] = perp
            if 2 <= tile <= 5 and indoor_map[prevy][prevx]:
                tile = 7
            wall_x = (py + perp * rdy) if side == 0 else (px + perp * rdx)
            wall_x -= math.floor(wall_x)
            tex_x = int(wall_x * TEX)
            if (side == 0 and rdx > 0) or (side == 1 and rdy < 0):
                tex_x = TEX - 1 - tex_x
            unit = proj / perp
            y1 = horizon + eye * unit
            y0 = horizon - wall_top_units * unit
            top = max(0.0, y0)
            bottom = min(float(VIEW_H), y1)
            h = int(math.ceil(bottom)) - int(top)
            if h <= 0:
                continue
            shade = min(SHADES - 1, int(perp * SHADE_PER_UNIT) + side)
            col = self.columns[tile][shade][tex_x]
            span = y1 - y0
            t0 = min(int((top - y0) / span * TEX_H), TEX_H - 1)
            t1 = min(TEX_H, max(t0 + 1, int(math.ceil((bottom - y0) / span * TEX_H))))
            piece = col.subsurface((0, t0, 1, t1 - t0))
            view.blit(pygame.transform.scale(piece, (COL_W, h)), (i * COL_W, int(top)))

        self.name_tags = []
        if title or not self.snap:
            return
        inv_det = 1.0 / (plx * diry - dirx * ply)
        sprites = []

        def add(x, y, img, world_h, lift=0.0, shade=True, tag=None):
            rx, ry = x - px, y - py
            depth = inv_det * (-ply * rx + plx * ry)
            if depth < 0.2:
                return
            tx = inv_det * (diry * rx - dirx * ry)
            sprites.append((depth, tx, img, world_h, lift, shade, tag))

        frozen = self.snap["fz"] > 0
        for pk in self.snap["k"]:
            add(pk[2], pk[3], self.pickup_art[pk[1]], 0.4,
                0.15 + math.sin(self.title_time * 4 + pk[0]) * 0.05, False)
        for d in self.snap["d"]:
            add(d[0], d[1], self.decoy_art, 0.35 + abs(math.sin(d[2] * 10)) * 0.2, 0.05, False)
        for rk in self.snap["r"]:
            add(rk[0], rk[1], self.rocket_art, 0.3, rk[2] - 0.15, False)
        for z in self.snap["z"]:
            zid, kind_i, _, _, hp, max_hp, flash, dying, anim = z
            sx, sy = self.smooth.get(("z", zid), (z[2], z[3]))
            art = self.zombie_art[kind_i]
            height = ZOMBIE_TYPES[KINDS[kind_i]]["height"]
            if dying > 0:
                img, h = art["dead"], height * max(0.05, dying / 0.6)
            elif flash:
                img, h = art["flash"], height
            elif frozen:
                img, h = art["frozen"][int(anim) % 2], height
            else:
                img, h = art["walk"][int(anim) % 2], height
            add(sx, sy, img, h)
        for p in self.snap["p"]:
            pid, name, _, _, _, _, hp, state = p[:8]
            if pid == self.pid or state == DEAD:
                continue
            sx, sy, sz = self.smooth.get(("p", pid), (p[2], p[3], p[4]))
            art = self.player_art[pid % 4]
            if state == DOWN:
                add(sx, sy, art["down"], 0.4, 0.0, True, (name + "  (DOWN)", (255, 80, 80), 0.6))
            else:
                img = art["walk"][int(self.anim.get(pid, 0)) % 2]
                add(sx, sy, img, 1.0, sz, True, (name, PLAYER_COLORS[pid % 4], 1.15 + sz))
        for e in self.effects:
            grow = 0.4 + 0.6 * (1 - e.life / e.max_life)
            size = e.size * grow
            if e.kind == "explosion":
                add(e.x, e.y, self.effect_art[e.kind], size, 0.0, False)
            else:
                add(e.x, e.y, self.effect_art[e.kind], size, e.lift - size * 0.5, False)

        sprites.sort(key=lambda s: -s[0])
        for depth, tx, img, world_h, lift, shade, tag in sprites:
            unit = proj / depth
            h = int(world_h * unit)
            iw, ih = img.get_size()
            w = int(h * iw / ih)
            screen_x = VIEW_W / 2 * (1 + tx / depth)
            bottom = horizon + (eye - lift) * unit
            if tag:
                col = int(screen_x) // COL_W
                if 0 <= col < NUM_RAYS and zbuf[col] > depth and depth < 25:
                    self.name_tags.append((screen_x, horizon + (eye - tag[2]) * unit, tag[0],
                                           tag[1], depth))
            if w < 1 or h < 1 or h > VIEW_H * 4:
                continue
            left = int(screen_x - w / 2)
            top = int(bottom - h)
            c0 = max(0, left // COL_W)
            c1 = min(NUM_RAYS - 1, (left + w) // COL_W)
            scaled = None
            c = c0
            while c <= c1:
                if zbuf[c] <= depth:
                    c += 1
                    continue
                start = c
                while c <= c1 and zbuf[c] > depth:
                    c += 1
                x0 = max(start * COL_W, left)
                x1 = min(c * COL_W, left + w)
                if x1 <= x0:
                    continue
                if scaled is None:
                    scaled = pygame.transform.scale(img, (w, h))
                    if shade:
                        f = 1 - min(SHADES - 1, int(depth * SHADE_PER_UNIT)) / SHADES * 0.92
                        scaled.fill((int(255 * f),) * 3, special_flags=pygame.BLEND_RGB_MULT)
                view.blit(scaled, (x0, top), area=pygame.Rect(x0 - left, 0, x1 - x0, h))

        if frozen:
            view.fill((10, 30, 60), special_flags=pygame.BLEND_RGB_ADD)
        if self.lightning > 0 and not inside:
            v = int(90 * self.lightning / 0.18)
            view.fill((v, v, v + 10), special_flags=pygame.BLEND_RGB_ADD)
        if self.flash > 0:
            view.fill((40, 30, 10), special_flags=pygame.BLEND_RGB_ADD)
        if self.pstate == DOWN:
            view.fill((60, 0, 0), special_flags=pygame.BLEND_RGB_ADD)

    # ----- 2D overlays

    def draw_rain(self):
        if self.world.indoor[int(self.y)][int(self.x)] and self.mode == "lobby":
            return
        for x, y, s in self.rain:
            pygame.draw.line(screen, (80, 90, 110), (x + 3, y - 18), (x, y), 1)

    def draw_gun(self):
        if self.pstate != ALIVE:
            return
        bx = math.sin(self.bob) * 14
        by = abs(math.cos(self.bob)) * 10 + self.recoil * 40
        if self.reload_timer > 0:
            by += 120
        cx = WIDTH // 2 + 90 + bx
        base = HEIGHT + by
        skin = (190, 150, 120)
        w = self.weapon
        if w == "pistol":
            pygame.draw.polygon(screen, skin, [(cx - 70, base), (cx - 30, base - 140),
                                               (cx + 30, base - 140), (cx + 60, base)])
            pygame.draw.rect(screen, (34, 34, 38), (cx - 22, base - 260, 44, 170), border_radius=4)
            pygame.draw.rect(screen, (55, 55, 62), (cx - 18, base - 256, 36, 120), border_radius=3)
            tip = (cx, base - 268)
        elif w == "shotgun":
            pygame.draw.rect(screen, (90, 60, 36), (cx - 40, base - 140, 80, 140), border_radius=8)
            pygame.draw.rect(screen, (40, 40, 44), (cx - 26, base - 330, 22, 220))
            pygame.draw.rect(screen, (40, 40, 44), (cx + 4, base - 330, 22, 220))
            pygame.draw.rect(screen, (110, 76, 46), (cx - 34, base - 230, 68, 50), border_radius=6)
            pygame.draw.circle(screen, skin, (int(cx - 60), int(base - 40)), 34)
            tip = (cx, base - 335)
        elif w == "rifle":
            pygame.draw.rect(screen, (26, 26, 30), (cx - 30, base - 300, 60, 300), border_radius=6)
            pygame.draw.rect(screen, (40, 40, 46), (cx - 12, base - 360, 24, 80))
            pygame.draw.rect(screen, (60, 60, 66), (cx + 26, base - 170, 30, 70), border_radius=4)
            pygame.draw.circle(screen, skin, (int(cx - 50), int(base - 60)), 30)
            tip = (cx, base - 365)
        elif w == "sniper":
            pygame.draw.rect(screen, (50, 60, 40), (cx - 26, base - 260, 52, 260), border_radius=6)
            pygame.draw.rect(screen, (30, 30, 34), (cx - 8, base - 400, 16, 160))
            pygame.draw.rect(screen, (20, 20, 22), (cx - 22, base - 230, 44, 90), border_radius=10)
            pygame.draw.circle(screen, (90, 140, 200), (int(cx), int(base - 230)), 14)
            tip = (cx, base - 405)
        else:
            pygame.draw.rect(screen, (60, 80, 50), (cx - 44, base - 380, 88, 380), border_radius=14)
            pygame.draw.rect(screen, (30, 30, 30), (cx - 34, base - 390, 68, 20), border_radius=6)
            pygame.draw.rect(screen, (40, 40, 40), (cx - 70, base - 200, 30, 60))
            tip = (cx, base - 395)
        if self.flash > 0 and w != "rocket":
            size = 75 if w == "shotgun" else 55
            pygame.draw.polygon(screen, (255, 200, 60), star_points(tip[0], tip[1] - 20, size, 22))
            pygame.draw.circle(screen, (255, 255, 220), (int(tip[0]), int(tip[1] - 20)), 16)

    def draw_radar(self):
        r = self.radar_r
        radar = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        radar.fill((20, 22, 28, 255))
        radar.blit(self.minimap, (int(r - self.x * 6), int(r - self.y * 6)))

        def dot(x, y, color, size):
            pygame.draw.circle(radar, color, (int(r + (x - self.x) * 6), int(r + (y - self.y) * 6)), size)

        for pk in self.snap["k"]:
            dot(pk[2], pk[3], PICKUP_STYLE[pk[1]][0], 4 if pk[1].startswith("w_") else 3)
        for z in self.snap["z"]:
            if z[7] == 0:
                dot(z[2], z[3], (255, 150, 40) if z[1] == 3 else (230, 40, 40), 4 if z[1] == 2 else 3)
        for p in self.snap["p"]:
            if p[0] != self.pid and p[7] != DEAD:
                dot(p[2], p[3], PLAYER_COLORS[p[0] % 4], 5)
                if p[7] == DOWN:
                    dot(p[2], p[3], (255, 255, 255), 7 if int(self.title_time * 4) % 2 else 2)
        a = self.angle
        pts = [(r + math.cos(a) * 9, r + math.sin(a) * 9),
               (r + math.cos(a + 2.5) * 7, r + math.sin(a + 2.5) * 7),
               (r + math.cos(a - 2.5) * 7, r + math.sin(a - 2.5) * 7)]
        pygame.draw.polygon(radar, PLAYER_COLORS[(self.pid or 0) % 4], pts)
        radar.blit(self.radar_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        x, y = 24, HEIGHT - r * 2 - 50
        screen.blit(radar, (x, y))
        pygame.draw.circle(screen, (0, 0, 0), (x + r, y + r), r, 4)
        bar = pygame.Rect(x, y + r * 2 + 12, r * 2, 12)
        pygame.draw.rect(screen, (20, 50, 20), bar)
        frac = clamp(self.hp / 100, 0, 1)
        pygame.draw.rect(screen, (80, 200, 90) if frac > 0.3 else (220, 50, 40),
                         (bar.x, bar.y, int(bar.width * frac), bar.height))
        pygame.draw.rect(screen, (0, 0, 0), bar, 2)

    def draw_ability(self, x, key, name, cooldown, total):
        rect = pygame.Rect(x, HEIGHT - 58, 120, 42)
        ready = cooldown <= 0
        pygame.draw.rect(screen, (15, 15, 20), rect, border_radius=8)
        if not ready:
            fill = rect.copy()
            fill.width = int(rect.width * (1 - cooldown / total))
            pygame.draw.rect(screen, (50, 50, 60), fill, border_radius=8)
        pygame.draw.rect(screen, (120, 220, 120) if ready else (70, 70, 80), rect, 2, border_radius=8)
        draw_text(screen, key, small_font, 14, (200, 200, 200), topleft=(x + 8, HEIGHT - 52))
        draw_text(screen, name, hud_font, 18, (255, 255, 255) if ready else (140, 140, 150),
                  topleft=(x + 8, HEIGHT - 36))

    def draw_hud(self):
        snap = self.snap
        draw_text(screen, f"{snap['sc']:,}", hud_font, 36, (255, 255, 255), topleft=(20, 16))
        # Team list
        y = 62
        for p in snap["p"]:
            pid, name, hp, state = p[0], p[1], p[6], p[7]
            color = PLAYER_COLORS[pid % 4]
            screen.fill(color, (20, y + 4, 10, 10))
            label = name + ("  (you)" if pid == self.pid else "")
            draw_text(screen, label, small_font, 15, (230, 230, 230), topleft=(36, y))
            if state == ALIVE:
                screen.fill((40, 40, 40), (36, y + 18, 120, 5))
                screen.fill((80, 200, 90), (36, y + 18, int(120 * clamp(hp / 100, 0, 1)), 5))
            elif state == DOWN:
                draw_text(screen, f"DOWN {int(p[8])}s", small_font, 13, (255, 80, 80),
                          topleft=(36, y + 16))
            else:
                draw_text(screen, "DEAD - back next wave", small_font, 13, (150, 150, 150),
                          topleft=(36, y + 16))
            y += 34
        draw_text(screen, f"WAVE {snap['w']}", hud_font, 30, (255, 255, 255), center=(WIDTH // 2, 30))
        draw_text(screen, f"{snap['left']} infected left", small_font, 16, (200, 200, 200),
                  center=(WIDTH // 2, 58))
        for i, (text, color, life) in enumerate(self.feed):
            draw_text(screen, text, small_font, 18, mix((0, 0, 0), color, clamp(life, 0, 1)),
                      center=(WIDTH // 2, 86 + i * 22))
        level = min(5, 1 + (snap["w"] - 1) // 2)
        for i in range(5):
            cx = WIDTH - 30 - (4 - i) * 34
            pts = star_points(cx, 32, 14, 6)
            if i < level:
                pygame.draw.polygon(screen, (255, 210, 60), pts)
            pygame.draw.polygon(screen, (30, 30, 30), pts, 2)
        if snap["mu"] > 1:
            draw_text(screen, f"x{snap['mu']} TEAM COMBO", hud_font, 24, (255, 200, 60),
                      topright=(WIDTH - 20, 56))
        # Weapon and ammo
        mag, reserve = self.ammo[self.weapon]
        draw_text(screen, WEAPONS[self.weapon]["name"], hud_font, 20, (200, 200, 210),
                  bottomright=(WIDTH - 20, HEIGHT - 62))
        draw_text(screen, f"{mag} / {reserve}", hud_font, 34,
                  (255, 90, 90) if mag <= WEAPONS[self.weapon]["mag"] // 4 else (255, 255, 255),
                  bottomright=(WIDTH - 20, HEIGHT - 20))
        if self.reload_timer > 0:
            draw_text(screen, "RELOADING", small_font, 16, (255, 220, 120),
                      bottomright=(WIDTH - 20, HEIGHT - 92))
        for i, w in enumerate(WEAPON_ORDER):
            rect = pygame.Rect(WIDTH - 20 - (5 - i) * 34, HEIGHT - 130, 30, 26)
            owned = w in self.owned
            pygame.draw.rect(screen, (255, 220, 80) if w == self.weapon else
                             ((90, 90, 100) if owned else (40, 40, 44)), rect, 2, border_radius=4)
            draw_text(screen, str(i + 1), small_font, 14,
                      (255, 255, 255) if owned else (70, 70, 70), shadow=False, center=rect.center)
        x0 = WIDTH // 2 - 195
        self.draw_ability(x0, "SHIFT", "DASH", self.dash_cd, DASH_COOLDOWN)
        self.draw_ability(x0 + 135, "F  (team)", "FREEZE", snap["fcd"], FREEZE_COOLDOWN)
        self.draw_ability(x0 + 270, "Q", "DECOY", self.decoy_cd, DECOY_COOLDOWN)
        self.draw_radar()
        for x, y, text, color, life, size in self.texts:
            draw_text(screen, text, hud_font, size, mix((0, 0, 0), color, clamp(life * 1.5, 0, 1)),
                      center=(int(x), int(y)))
        if snap["bn"] > 0:
            fade = clamp(snap["bn"], 0, 1)
            draw_text(screen, f"WAVE {snap['w']}", title_font, 110, mix((0, 0, 0), (230, 50, 40), fade),
                      center=(WIDTH // 2, HEIGHT // 2 - 130))
            if snap["w"] == 1:
                tip = "Guns are hidden inside the buildings. Go find them."
            else:
                tip = {2: "Runners incoming.", 3: "Brutes have joined the horde.",
                       4: "Orange ones explode. Use that."}.get(snap["w"], "Stick together.")
            draw_text(screen, tip, small_font, 20, mix((0, 0, 0), (230, 230, 230), fade),
                      center=(WIDTH // 2, HEIGHT // 2 - 60))
        # Revive prompt
        if self.pstate == ALIVE:
            for p in snap["p"]:
                if p[0] != self.pid and p[7] == DOWN and math.hypot(p[2] - self.x, p[3] - self.y) < REVIVE_RANGE:
                    draw_text(screen, f"HOLD E TO REVIVE {p[1]}", hud_font, 26, (255, 255, 255),
                              center=(WIDTH // 2, HEIGHT // 2 + 90))
                    bar = pygame.Rect(WIDTH // 2 - 120, HEIGHT // 2 + 112, 240, 10)
                    pygame.draw.rect(screen, (40, 40, 40), bar)
                    pygame.draw.rect(screen, (120, 255, 140),
                                     (bar.x, bar.y, int(bar.width * p[9] / REVIVE_TIME), bar.height))
                    break
        elif self.pstate == DOWN:
            draw_text(screen, "YOU'RE DOWN!", title_font, 70, (255, 60, 60), center=(WIDTH // 2, HEIGHT // 2 - 30))
            draw_text(screen, f"A teammate can revive you with E.  Bleeding out in {int(self.down_t)}s",
                      small_font, 18, (255, 255, 255), center=(WIDTH // 2, HEIGHT // 2 + 30))
            if self.revive_prog > 0:
                bar = pygame.Rect(WIDTH // 2 - 120, HEIGHT // 2 + 56, 240, 10)
                pygame.draw.rect(screen, (40, 40, 40), bar)
                pygame.draw.rect(screen, (120, 255, 140),
                                 (bar.x, bar.y, int(bar.width * self.revive_prog / REVIVE_TIME), bar.height))
        else:
            draw_text(screen, "YOU DIED", title_font, 70, (200, 40, 40), center=(WIDTH // 2, HEIGHT // 2 - 30))
            draw_text(screen, "You'll respawn when your team clears this wave.", small_font, 18,
                      (255, 255, 255), center=(WIDTH // 2, HEIGHT // 2 + 30))
        # Crosshair
        if not self.zoomed:
            cx, cy = WIDTH // 2, HEIGHT // 2
            color = (255, 60, 60) if self.hitmarker > 0 else (255, 255, 255)
            gap = 14 if self.weapon == "shotgun" else 6
            for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
                pygame.draw.line(screen, color, (cx + dx * gap, cy + dy * gap),
                                 (cx + dx * (gap + 10), cy + dy * (gap + 10)), 2)
        # Scoreboard
        if pygame.key.get_pressed()[pygame.K_TAB]:
            box = pygame.Rect(WIDTH // 2 - 230, 150, 460, 70 + 34 * len(snap["p"]))
            self.overlay.fill((0, 0, 0, 0))
            pygame.draw.rect(self.overlay, (0, 0, 0, 190), box, border_radius=10)
            screen.blit(self.overlay, (0, 0))
            draw_text(screen, "PLAYER", small_font, 16, (180, 180, 180), topleft=(box.x + 20, box.y + 16))
            draw_text(screen, "KILLS", small_font, 16, (180, 180, 180), topleft=(box.x + 280, box.y + 16))
            draw_text(screen, "DOWNS", small_font, 16, (180, 180, 180), topleft=(box.x + 370, box.y + 16))
            for i, p in enumerate(sorted(snap["p"], key=lambda q: -q[11])):
                yy = box.y + 50 + i * 34
                draw_text(screen, p[1], hud_font, 22, PLAYER_COLORS[p[0] % 4], topleft=(box.x + 20, yy))
                draw_text(screen, str(p[11]), hud_font, 22, (255, 255, 255), topleft=(box.x + 290, yy))
                draw_text(screen, str(p[12]), hud_font, 22, (255, 255, 255), topleft=(box.x + 380, yy))

    def draw_name_tags(self):
        for sx, sy, text, color, depth in self.name_tags:
            size = int(clamp(26 - depth, 12, 22))
            draw_text(screen, text, small_font, size, color, center=(int(sx * 2), int(sy * 2) - 8))

    # ----- screens

    def draw_menu_backdrop(self):
        self.render_view(title=True)
        pygame.transform.scale(self.view, (WIDTH, HEIGHT), screen)
        self.overlay.fill((0, 0, 0, 120))
        screen.blit(self.overlay, (0, 0))
        for x, y, s in self.rain:
            pygame.draw.line(screen, (80, 90, 110), (x + 3, y - 18), (x, y), 1)
        draw_text(screen, "K'TAH", title_font, 130, (210, 40, 35), center=(WIDTH // 2, 140))
        draw_text(screen, "C O - O P   :   D E A D   C I T Y", hud_font, 30, (230, 230, 230),
                  center=(WIDTH // 2, 230))

    def draw_input_box(self, prompt, value, hint):
        draw_text(screen, prompt, hud_font, 30, (255, 255, 255), center=(WIDTH // 2, 340))
        box = pygame.Rect(WIDTH // 2 - 220, 380, 440, 54)
        pygame.draw.rect(screen, (10, 10, 14), box, border_radius=8)
        pygame.draw.rect(screen, (255, 210, 60), box, 2, border_radius=8)
        cursor = "_" if int(self.title_time * 2) % 2 == 0 else " "
        draw_text(screen, value + cursor, hud_font, 30, (255, 255, 255), shadow=False,
                  midleft=(box.x + 16, box.centery))
        draw_text(screen, hint, small_font, 16, (190, 190, 200), center=(WIDTH // 2, 460))

    def draw(self):
        if self.mode in ("name", "ip", "choose", "connecting", "disconnected"):
            self.draw_menu_backdrop()
            if self.mode == "name":
                self.draw_input_box("ENTER YOUR NAME", self.name, "Press Enter when done")
            elif self.mode == "ip":
                self.draw_input_box("HOST'S IP ADDRESS", self.ip,
                                    "Ask your host for it (Tailscale IPs start with 100.)   Esc = back")
            elif self.mode == "choose":
                draw_text(screen, f"Hi {self.name}!", hud_font, 30, (255, 255, 255), center=(WIDTH // 2, 330))
                draw_text(screen, "1   HOST A GAME", hud_font, 36, (255, 210, 60), center=(WIDTH // 2, 400))
                draw_text(screen, "2   JOIN A FRIEND'S GAME", hud_font, 36, (150, 220, 255),
                          center=(WIDTH // 2, 460))
                draw_text(screen, "Esc = change name", small_font, 16, (170, 170, 180),
                          center=(WIDTH // 2, 520))
            elif self.mode == "connecting":
                draw_text(screen, f"CONNECTING TO {self.ip} ...", hud_font, 30, (255, 255, 255),
                          center=(WIDTH // 2, 400))
            else:
                draw_text(screen, "DISCONNECTED", hud_font, 40, (255, 80, 80), center=(WIDTH // 2, 380))
                draw_text(screen, "Esc to quit", small_font, 18, (200, 200, 200), center=(WIDTH // 2, 440))
            if self.error:
                draw_text(screen, self.error, small_font, 17, (255, 120, 120), center=(WIDTH // 2, 600))
            return
        st = self.snap["st"] if self.snap else "lobby"
        if st == "lobby":
            self.draw_menu_backdrop()
            if self.server:
                draw_text(screen, "YOU'RE HOSTING. Tell friends to join with one of these IPs:",
                          small_font, 18, (230, 230, 230), center=(WIDTH // 2, 300))
                draw_text(screen, "   ".join(self.my_ips), hud_font, 30, (255, 210, 60),
                          center=(WIDTH // 2, 340))
                draw_text(screen, f"(port {PORT})", small_font, 15, (170, 170, 180), center=(WIDTH // 2, 372))
            else:
                draw_text(screen, "CONNECTED! Waiting for the host to start...", hud_font, 26,
                          (150, 220, 255), center=(WIDTH // 2, 330))
            players = self.snap["p"] if self.snap else []
            for i, p in enumerate(players):
                draw_text(screen, p[1] + ("  (you)" if p[0] == self.pid else ""), hud_font, 30,
                          PLAYER_COLORS[p[0] % 4], center=(WIDTH // 2, 430 + i * 42))
            if self.server:
                pulse = int(160 + 95 * abs(math.sin(self.title_time * 3)))
                draw_text(screen, f"PRESS ENTER TO START  ({len(players)}/4 players)", hud_font, 30,
                          (pulse, pulse, pulse), center=(WIDTH // 2, 640))
            return
        self.render_view()
        screen.fill((0, 0, 0))
        ox = int(random.uniform(-self.shake, self.shake))
        oy = int(random.uniform(-self.shake, self.shake))
        if ox or oy:
            screen.blit(pygame.transform.scale(self.view, (WIDTH, HEIGHT)), (ox, oy))
        else:
            pygame.transform.scale(self.view, (WIDTH, HEIGHT), screen)
        if not self.world.indoor[int(self.y)][int(self.x)]:
            self.draw_rain()
        self.draw_name_tags()
        if self.zoomed:
            screen.blit(self.scope, (0, 0))
        else:
            self.draw_gun()
        if self.hurt_flash > 0:
            self.overlay.fill((200, 0, 0, int(150 * self.hurt_flash / 0.4)))
            screen.blit(self.overlay, (0, 0))
        self.draw_hud()
        if st == "gameover":
            self.overlay.fill((0, 0, 0, 150))
            screen.blit(self.overlay, (0, 0))
            draw_text(screen, "WASTED", title_font, 140, (200, 30, 30), center=(WIDTH // 2, 230))
            draw_text(screen, f"TEAM SCORE {self.snap['sc']:,}   -   WAVE {self.snap['w']}", hud_font, 30,
                      (255, 255, 255), center=(WIDTH // 2, 330))
            for i, p in enumerate(sorted(self.snap["p"], key=lambda q: -q[11])):
                draw_text(screen, f"{p[1]}   {p[11]} kills", hud_font, 26, PLAYER_COLORS[p[0] % 4],
                          center=(WIDTH // 2, 390 + i * 38))
            msg = "ENTER to play again   ESC to quit" if self.server else "Waiting for the host to restart...  (ESC to quit)"
            draw_text(screen, msg, small_font, 20, (220, 220, 220), center=(WIDTH // 2, 590))
        elif self.menu_open:
            self.overlay.fill((0, 0, 0, 150))
            screen.blit(self.overlay, (0, 0))
            draw_text(screen, "MENU", title_font, 100, (255, 255, 255), center=(WIDTH // 2, HEIGHT // 2 - 60))
            draw_text(screen, "Esc = back to the game      L = leave", small_font, 20, (220, 220, 220),
                      center=(WIDTH // 2, HEIGHT // 2 + 20))
            draw_text(screen, "(the game keeps running for your team)", small_font, 16, (170, 170, 170),
                      center=(WIDTH // 2, HEIGHT // 2 + 50))


game = Client()

while True:
    dt = min(clock.tick(60) / 1000, 0.05)
    for event in pygame.event.get():
        game.handle_event(event)
    game.update(dt)
    game.draw()
    pygame.display.flip()
