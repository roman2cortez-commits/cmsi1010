"""K'tah 3D: Dead City -- a first-person take on the CMSI 1010 K'tah lab.

It fakes 3D with "raycasting" (the trick behind Wolfenstein 3D and the
original Doom): for every column of the screen we shoot a ray into a 2D
grid map, find the wall it hits, and draw that wall slice taller when it
is close and shorter when it is far away. Zombies and pickups are flat
pictures ("sprites") scaled the same way.

Controls
  Mouse / Left-Right arrows : look        WASD          : move / strafe
  Left click (hold)         : shoot       R             : reload
  Space                     : dash        F             : freeze zombies
  Q                         : throw a decoy flare
  P / Esc                   : pause       Enter         : start / restart
"""
import math
import os
import random
from collections import deque
from dataclasses import dataclass

import pygame
import pygame.freetype

pygame.init()
WIDTH, HEIGHT = 1024, 768
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("K'tah 3D: Dead City")
clock = pygame.time.Clock()
title_font = pygame.freetype.SysFont('impact,arialblack,arial', 120)
hud_font = pygame.freetype.SysFont('impact,arialblack,arial', 28)
small_font = pygame.freetype.SysFont('consolas,couriernew,arial', 18)

HIGHSCORE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ktah3d_highscore.txt")

# The 3D view is drawn at half resolution, then stretched to the window.
# That keeps it fast in pure Python and gives it a retro pixel look.
VIEW_W, VIEW_H = 512, 384
COL_W = 2
NUM_RAYS = VIEW_W // COL_W
FOV = math.radians(70)
PLANE_LEN = math.tan(FOV / 2)
WALL_H = 2.0               # buildings are two "units" tall
TEX, TEX_H = 64, 128
SHADES = 10
SHADE_PER_UNIT = 0.45
FOG = (14, 16, 26)
MOUSE_SENS = 0.0025
TURN_SPEED = 2.6

MAP_W = MAP_H = 33

ZOMBIE_TYPES = {
    "walker": dict(radius=0.30, speed=1.1, hp=2, damage=12, points=100,
                   height=0.95, body=26, skin=(120, 160, 90),
                   shirt=(70, 80, 110)),
    "runner": dict(radius=0.25, speed=2.6, hp=1, damage=8, points=150,
                   height=0.90, body=20, skin=(170, 190, 100),
                   shirt=(120, 50, 50)),
    "brute": dict(radius=0.45, speed=0.8, hp=12, damage=30, points=500,
                  height=1.30, body=40, skin=(90, 130, 80),
                  shirt=(50, 50, 55)),
    "boomer": dict(radius=0.35, speed=1.4, hp=3, damage=0, points=250,
                   height=1.00, body=34, skin=(215, 150, 70),
                   shirt=(150, 110, 60)),
}

FREEZE_TIME, FREEZE_COOLDOWN = 4.0, 15.0
DECOY_TIME, DECOY_COOLDOWN = 5.0, 12.0
DASH_TIME, DASH_COOLDOWN = 0.18, 1.4
EXPLOSION_RADIUS = 2.2


# ---------------------------------------------------------------- helpers

def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def mix(c1, c2, t):
    return tuple(int(clamp(a + (b - a) * t, 0, 255)) for a, b in zip(c1, c2))


def vary(color, rng, amount):
    return tuple(int(clamp(c + rng.randint(-amount, amount), 0, 255))
                 for c in color)


def draw_text(surf, text, font, size, color, shadow=True, **anchor):
    rect = font.get_rect(text, size=size)
    for key, value in anchor.items():
        setattr(rect, key, value)
    if shadow:
        font.render_to(surf, (rect.x + 3, rect.y + 3), text, (0, 0, 0),
                       size=size)
    font.render_to(surf, rect, text, color, size=size)
    return rect


def star_points(cx, cy, outer, inner):
    pts = []
    for i in range(10):
        r = outer if i % 2 == 0 else inner
        a = -math.pi / 2 + i * math.pi / 5
        pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    return pts


def load_highscore():
    try:
        with open(HIGHSCORE_FILE) as f:
            return int(f.read().strip() or 0)
    except (OSError, ValueError):
        return 0


def save_highscore(score):
    try:
        with open(HIGHSCORE_FILE, "w") as f:
            f.write(str(score))
    except OSError:
        pass


def capture_mouse(on):
    """Hide and lock the mouse while playing so it can turn you freely."""
    pygame.event.set_grab(on)
    pygame.mouse.set_visible(not on)
    pygame.mouse.get_rel()


# ---------------------------------------------------------------- the city

def build_map():
    """0 = street, 1 = outer wall, 2-5 = buildings, 6 = hedge."""
    rng = random.Random(1010)
    grid = [[0] * MAP_W for _ in range(MAP_H)]
    for y in range(MAP_H):
        for x in range(MAP_W):
            if x in (0, MAP_W - 1) or y in (0, MAP_H - 1):
                grid[y][x] = 1
    for by in range(4):
        for bx in range(4):
            x0, y0 = bx * 8 + 2, by * 8 + 2
            style = rng.random()
            if style < 0.2:
                # A park: open ground with a few hedges
                for _ in range(4):
                    grid[y0 + rng.randint(0, 4)][x0 + rng.randint(0, 4)] = 6
                continue
            tex = rng.choice([2, 3, 4, 5])
            for y in range(y0, y0 + 5):
                for x in range(x0, x0 + 5):
                    grid[y][x] = tex
            if rng.random() < 0.45:
                # Carve an alley straight through the block
                if rng.random() < 0.5:
                    for x in range(x0, x0 + 5):
                        grid[y0 + 2][x] = 0
                else:
                    for y in range(y0, y0 + 5):
                        grid[y][x0 + 2] = 0
    return grid


def noise(surf, rng, count, base, amount, size=2):
    w, h = surf.get_size()
    for _ in range(count):
        surf.fill(vary(base, rng, amount),
                  (rng.randrange(w), rng.randrange(h), size, size))


def make_texture(kind, rng):
    s = pygame.Surface((TEX, TEX_H))
    lit = (240, 200, 110)
    dark = (24, 28, 38)
    if kind == 1:            # concrete perimeter wall with graffiti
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
    elif kind == 2:          # brick apartments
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
    elif kind == 3:          # concrete offices
        s.fill((96, 98, 104))
        noise(s, rng, 300, (96, 98, 104), 10)
        for y in range(6, TEX_H, 24):
            s.fill((30, 38, 52), (0, y, TEX, 11))
            for x in range(0, TEX, 16):
                if rng.random() < 0.25:
                    s.fill((210, 220, 200), (x + 2, y + 2, 12, 7))
            s.fill((70, 72, 78), (0, y + 11, TEX, 2))
    elif kind == 4:          # glass tower
        s.fill((18, 38, 50))
        for y in range(0, TEX_H, 16):
            for x in range(0, TEX, 16):
                if rng.random() < 0.2:
                    s.fill((170, 210, 190), (x + 2, y + 2, 12, 12))
                else:
                    s.fill(vary((24, 50, 64), rng, 8), (x + 2, y + 2, 12, 12))
        for i in range(0, TEX, 16):
            s.fill((60, 90, 100), (i, 0, 2, TEX_H))
        for i in range(0, TEX_H, 16):
            s.fill((60, 90, 100), (0, i, TEX, 2))
    elif kind == 5:          # storefront with neon
        s.fill((84, 72, 96))
        noise(s, rng, 300, (84, 72, 96), 10)
        for y in range(10, TEX_H - 50, 26):
            for x in (8, 36):
                s.fill(lit if rng.random() < 0.35 else dark, (x, y, 20, 16))
        neon = rng.choice([(255, 60, 170), (60, 230, 255), (120, 255, 90)])
        s.fill((20, 20, 24), (0, TEX_H - 48, TEX, 48))
        s.fill(neon, (2, TEX_H - 46, TEX - 4, 4))
        s.fill((30, 60, 72), (4, TEX_H - 38, 38, 36))
        s.fill(mix((30, 60, 72), neon, 0.25), (6, TEX_H - 36, 34, 6))
        s.fill((60, 50, 40), (46, TEX_H - 38, 14, 38))
    elif kind == 6:          # hedge
        s.fill((18, 52, 22))
        noise(s, rng, 900, (30, 80, 34), 22, 3)
    return s


def shaded_columns(tex):
    """Pre-make each texture at SHADES levels of darkness and fog, cut into
    1-pixel-wide columns, so drawing a wall slice is just scale + blit."""
    levels = []
    for s in range(SHADES):
        f = 1 - s / SHADES * 0.92
        t = tex.copy()
        t.fill((int(255 * f),) * 3, special_flags=pygame.BLEND_RGB_MULT)
        t.fill(tuple(int(c * (1 - f)) for c in FOG),
               special_flags=pygame.BLEND_RGB_ADD)
        levels.append([t.subsurface((x, 0, 1, TEX_H)) for x in range(TEX)])
    return levels


def make_backdrop():
    """Night sky above the horizon and wet asphalt below it. It is a bit
    taller than the view so the camera can bob up and down."""
    extra = 20
    bd = pygame.Surface((VIEW_W, VIEW_H + extra * 2))
    horizon = VIEW_H // 2 + extra
    for y in range(horizon):
        t = (y / horizon) ** 2
        bd.fill(mix((3, 4, 12), mix(FOG, (60, 36, 40), 0.35), t), (0, y, VIEW_W, 1))
    rng = random.Random(7)
    for _ in range(60):
        bd.fill((200, 200, 220), (rng.randrange(VIEW_W), rng.randrange(horizon // 2), 1, 1))
    for y in range(horizon, bd.get_height()):
        t = (y - horizon) / (bd.get_height() - horizon)
        bd.fill(mix(FOG, (50, 50, 58), t ** 0.8), (0, y, VIEW_W, 1))
    return bd, extra


# ---------------------------------------------------------------- sprites

def make_zombie_frames(kind):
    t = ZOMBIE_TYPES[kind]
    skin, shirt = t["skin"], t["shirt"]
    bw = t["body"]
    rng = random.Random(kind)
    frames = []
    for step in (0, 1):
        s = pygame.Surface((64, 128), pygame.SRCALPHA)
        cx = 32
        pants = (40, 40, 50)
        lift_l = 6 if step == 0 else 0
        lift_r = 0 if step == 0 else 6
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
                pygame.draw.circle(s, (90, 20, 20),
                                   (cx + rng.randint(-bw // 3, bw // 3),
                                    50 + rng.randint(0, 28)), rng.randint(2, 5))
        # Arms reaching toward you
        arm_y_l = 42 + (4 if step else 0)
        arm_y_r = 42 + (0 if step else 4)
        s.fill(shirt, (cx - bw // 2 - 9, arm_y_l, 10, 24))
        s.fill(shirt, (cx + bw // 2 - 1, arm_y_r, 10, 24))
        pygame.draw.circle(s, skin, (cx - bw // 2 - 4, arm_y_l + 26), 6)
        pygame.draw.circle(s, skin, (cx + bw // 2 + 4, arm_y_r + 26), 6)
        # Head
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


def make_glow(color, size, label=None):
    s = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    for r in range(c, 0, -2):
        a = int(255 * (1 - r / c) ** 0.6)
        pygame.draw.circle(s, (*color, a), (c, c), r)
    if label:
        draw_text(s, label, hud_font, size // 2, (255, 255, 255), shadow=False,
                  center=(c, c))
    return s


PICKUP_COLORS = {
    "health": ((230, 50, 60), "+"),
    "ammo": ((230, 190, 50), "A"),
    "minigun": ((160, 90, 240), "M"),
}


# ---------------------------------------------------------------- classes

@dataclass
class Agent:
    x: float
    y: float
    radius: float
    speed: float

    def distance_to(self, other):
        return math.hypot(self.x - other.x, self.y - other.y)

    def is_collided_with(self, other):
        return self.distance_to(other) < self.radius + other.radius


@dataclass
class Player(Agent):
    x: float = 16.5
    y: float = 16.5
    radius: float = 0.25
    speed: float = 3.4
    angle: float = 0.0
    health: float = 100
    max_health: float = 100
    mag: int = 12
    mag_size: int = 12
    reserve: int = 72
    reload_timer: float = 0
    fire_timer: float = 0
    minigun_timer: float = 0
    dash_timer: float = 0
    dash_cooldown: float = 0
    dash_dir: tuple = (1.0, 0.0)
    invuln: float = 0
    bob: float = 0
    recoil: float = 0
    flash: float = 0


@dataclass
class Zombie(Agent):
    kind: str = "walker"
    hp: float = 2
    max_hp: float = 2
    damage: float = 10
    points: int = 100
    height: float = 1.0
    attack_cd: float = 0
    anim: float = 0
    hit_flash: float = 0
    dying: float = 0
    dead: bool = False


@dataclass
class Pickup:
    x: float
    y: float
    kind: str
    life: float = 15.0
    bob: float = 0


@dataclass
class Effect:
    x: float
    y: float
    kind: str
    life: float
    max_life: float
    size: float
    lift: float = 0.0


@dataclass
class FloatText:
    x: float
    y: float
    text: str
    color: tuple
    life: float = 1.0
    size: int = 24


# ---------------------------------------------------------------- game

class Game:
    def __init__(self):
        self.grid = build_map()
        rng = random.Random(99)
        self.columns = {k: shaded_columns(make_texture(k, rng)) for k in range(1, 7)}
        self.backdrop, self.backdrop_extra = make_backdrop()
        self.zombie_art = {k: make_zombie_frames(k) for k in ZOMBIE_TYPES}
        self.pickup_art = {k: make_glow(c, 48, label) for k, (c, label) in PICKUP_COLORS.items()}
        self.decoy_art = make_glow((255, 80, 30), 48)
        self.effect_art = {
            "spark": make_glow((255, 220, 120), 32),
            "blood": make_glow((150, 20, 20), 48),
            "goo": make_glow((90, 200, 60), 48),
            "explosion": make_glow((255, 150, 40), 96),
        }
        # Only spawn zombies in street cells you can actually reach
        self.compute_flow(16.5, 16.5)
        self.open_cells = [(x, y) for y in range(MAP_H) for x in range(MAP_W)
                           if self.flow[y][x] >= 0]
        self.view = pygame.Surface((VIEW_W, VIEW_H))
        self.overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.zbuf = [0.0] * NUM_RAYS
        self.minimap = self.make_minimap()
        self.radar_r = 85
        self.radar_mask = pygame.Surface((self.radar_r * 2, self.radar_r * 2), pygame.SRCALPHA)
        self.radar_mask.fill((0, 0, 0, 0))
        pygame.draw.circle(self.radar_mask, (255, 255, 255, 255),
                           (self.radar_r, self.radar_r), self.radar_r)
        self.rain = [[random.uniform(0, WIDTH), random.uniform(0, HEIGHT),
                      random.uniform(700, 1000)] for _ in range(160)]
        self.highscore = load_highscore()
        self.state = "title"
        self.title_time = 0
        self.reset()

    def make_minimap(self):
        mm = pygame.Surface((MAP_W * 6, MAP_H * 6))
        mm.fill((44, 48, 58))
        colors = {1: (20, 20, 24), 2: (110, 80, 70), 3: (100, 102, 110),
                  4: (60, 100, 120), 5: (110, 90, 130), 6: (40, 90, 45)}
        for y in range(MAP_H):
            for x in range(MAP_W):
                tile = self.grid[y][x]
                if tile:
                    mm.fill(colors[tile], (x * 6, y * 6, 6, 6))
        return mm

    # ----- setup

    def reset(self):
        self.player = Player()
        self.zombies, self.pickups, self.effects, self.texts = [], [], [], []
        self.score = self.kills = self.wave = 0
        self.combo, self.combo_timer = 0, 0
        self.to_spawn, self.spawn_timer = [], 0
        self.banner_timer = 0
        self.frozen_timer = self.freeze_cd = 0
        self.decoy, self.decoy_timer, self.decoy_cd = None, 0, 0
        self.shake = self.hurt_flash = self.hitmarker = 0
        self.lightning, self.lightning_timer = 0, random.uniform(10, 25)
        self.time_alive = 0
        self.new_record = False
        self.snapshot = None
        self.flow = None
        self.flow_timer = 0
        self.next_wave()

    def next_wave(self):
        self.wave += 1
        count = 5 + self.wave * 3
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
        self.spawn_timer = 2.5
        self.banner_timer = 3.0

    def multiplier(self):
        return min(8, 1 + self.combo // 5)

    def threat_level(self):
        return min(5, 1 + (self.wave - 1) // 2)

    # ----- world helpers

    def is_wall(self, x, y):
        ix, iy = int(x), int(y)
        if ix < 0 or iy < 0 or ix >= MAP_W or iy >= MAP_H:
            return True
        return self.grid[iy][ix] != 0

    def blocked(self, x, y, r):
        return (self.is_wall(x - r, y - r) or self.is_wall(x + r, y - r) or
                self.is_wall(x - r, y + r) or self.is_wall(x + r, y + r))

    def slide(self, agent, dx, dy):
        """Move with wall collision, sliding along walls."""
        if not self.blocked(agent.x + dx, agent.y, agent.radius):
            agent.x += dx
        if not self.blocked(agent.x, agent.y + dy, agent.radius):
            agent.y += dy

    def ray_distance(self, ox, oy, dx, dy):
        """How far a ray from (ox, oy) in unit direction (dx, dy) travels
        before hitting a wall (a classic DDA grid walk)."""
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
        for _ in range(80):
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
        return 60.0

    def compute_flow(self, tx, ty):
        """Breadth-first search outward from the target so every street
        cell knows how many steps it is from the player. Zombies walk
        downhill on these numbers, which lets them chase you around
        buildings."""
        dist = [[-1] * MAP_W for _ in range(MAP_H)]
        sx, sy = int(tx), int(ty)
        dist[sy][sx] = 0
        q = deque([(sx, sy)])
        while q:
            x, y = q.popleft()
            d = dist[y][x] + 1
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if self.grid[ny][nx] == 0 and dist[ny][nx] < 0:
                    dist[ny][nx] = d
                    q.append((nx, ny))
        self.flow = dist

    def next_waypoint(self, z, tx, ty):
        cx, cy = int(z.x), int(z.y)
        d = self.flow[cy][cx]
        if d <= 1:
            return tx, ty
        best, best_d = None, d
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = cx + dx, cy + dy
                if self.grid[ny][nx]:
                    continue
                if dx and dy and (self.grid[cy][nx] or self.grid[ny][cx]):
                    continue
                nd = self.flow[ny][nx]
                if 0 <= nd < best_d:
                    best, best_d = (nx + 0.5, ny + 0.5), nd
        return best or (tx, ty)

    def spawn_zombie(self, kind):
        p = self.player
        for _ in range(30):
            x, y = random.choice(self.open_cells)
            if math.hypot(x + 0.5 - p.x, y + 0.5 - p.y) > 9:
                break
        t = ZOMBIE_TYPES[kind]
        scale = 1 + 0.04 * (self.wave - 1)
        hp = t["hp"] + (0 if kind == "runner" else (self.wave - 1) // 4)
        self.zombies.append(Zombie(
            x=x + 0.5, y=y + 0.5, radius=t["radius"],
            speed=t["speed"] * scale * random.uniform(0.85, 1.15),
            kind=kind, hp=hp, max_hp=hp, damage=t["damage"],
            points=t["points"], height=t["height"],
            anim=random.uniform(0, 6)))

    # ----- effects

    def effect(self, x, y, kind, life, size, lift=0.4):
        self.effects.append(Effect(x, y, kind, life, life, size, lift))

    def float_text(self, text, color, size=24, dx=0, dy=0):
        self.texts.append(FloatText(WIDTH / 2 + dx, HEIGHT / 2 - 60 + dy,
                                    text, color, 1.0, size))

    # ----- actions

    def shoot(self):
        p = self.player
        minigun = p.minigun_timer > 0
        if not minigun:
            p.mag -= 1
        p.fire_timer = 0.07 if minigun else 0.16
        p.recoil = 1.0
        p.flash = 0.06
        self.shake = max(self.shake, 4 if minigun else 3)
        spread = 0.04 if minigun else 0.012
        a = p.angle + random.uniform(-spread, spread)
        dx, dy = math.cos(a), math.sin(a)
        wall = self.ray_distance(p.x, p.y, dx, dy)
        target, best = None, wall
        for z in self.zombies:
            if z.dead:
                continue
            rx, ry = z.x - p.x, z.y - p.y
            along = rx * dx + ry * dy
            if along <= 0 or along >= best:
                continue
            if abs(rx * dy - ry * dx) < z.radius * 1.15:
                target, best = z, along
        if target:
            target.hp -= 1
            target.hit_flash = 0.08
            self.hitmarker = 0.12
            self.slide(target, dx * 0.12 / target.radius * 0.3,
                       dy * 0.12 / target.radius * 0.3)
            self.effect(target.x - dx * 0.3, target.y - dy * 0.3,
                        "goo", 0.25, 0.5, target.height * 0.6)
            if target.hp <= 0:
                self.kill(target)
        else:
            self.effect(p.x + dx * (wall - 0.05), p.y + dy * (wall - 0.05),
                        "spark", 0.12, 0.25, random.uniform(0.3, 0.8))
        if p.mag == 0 and p.reserve > 0:
            self.start_reload()

    def start_reload(self):
        p = self.player
        if p.reload_timer <= 0 and p.mag < p.mag_size and p.reserve > 0:
            p.reload_timer = 1.1

    def move_input(self):
        keys = pygame.key.get_pressed()
        fwd = int(keys[pygame.K_w] or keys[pygame.K_UP]) - int(keys[pygame.K_s] or keys[pygame.K_DOWN])
        side = int(keys[pygame.K_d]) - int(keys[pygame.K_a])
        p = self.player
        dx, dy = math.cos(p.angle), math.sin(p.angle)
        mx = dx * fwd - dy * side
        my = dy * fwd + dx * side
        return mx, my

    def dash(self):
        p = self.player
        if p.dash_cooldown > 0:
            return
        mx, my = self.move_input()
        if mx == 0 and my == 0:
            mx, my = math.cos(p.angle), math.sin(p.angle)
        length = math.hypot(mx, my)
        p.dash_dir = (mx / length, my / length)
        p.dash_timer = DASH_TIME
        p.dash_cooldown = DASH_COOLDOWN
        p.invuln = max(p.invuln, 0.3)

    def freeze(self):
        if self.freeze_cd <= 0:
            self.frozen_timer = FREEZE_TIME
            self.freeze_cd = FREEZE_COOLDOWN
            self.float_text("FREEZE!", (150, 210, 255), 34)

    def throw_decoy(self):
        if self.decoy_cd > 0:
            return
        p = self.player
        dx, dy = math.cos(p.angle), math.sin(p.angle)
        d = clamp(self.ray_distance(p.x, p.y, dx, dy) - 0.4, 0.3, 5.0)
        self.decoy = (p.x + dx * d, p.y + dy * d)
        self.decoy_timer = DECOY_TIME
        self.decoy_cd = DECOY_COOLDOWN
        self.compute_flow(*self.decoy)

    def kill(self, z):
        if z.dead:
            return
        z.dead = True
        z.dying = 0.6
        self.kills += 1
        self.combo += 1
        self.combo_timer = 2.5
        pts = z.points * self.multiplier()
        self.score += pts
        self.float_text(f"+{pts}", (255, 240, 160), 26,
                        random.randint(-40, 40), random.randint(-10, 10))
        self.effect(z.x, z.y, "goo", 0.4, 1.0, z.height * 0.5)
        self.shake = max(self.shake, 8 if z.kind == "brute" else 2)
        r = random.random()
        if r < 0.08:
            self.pickups.append(Pickup(z.x, z.y, "health"))
        elif r < 0.18:
            self.pickups.append(Pickup(z.x, z.y, "ammo"))
        elif r < 0.205:
            self.pickups.append(Pickup(z.x, z.y, "minigun"))
        if z.kind == "boomer":
            self.explode(z.x, z.y)

    def explode(self, x, y):
        self.effect(x, y, "explosion", 0.5, 2.6, 0.0)
        self.shake = max(self.shake, 18)
        p = self.player
        d = math.hypot(p.x - x, p.y - y)
        if d < 8:
            self.float_text("BOOM!", (255, 150, 40), 40, 0, -60)
        for other in self.zombies:
            if not other.dead and math.hypot(other.x - x, other.y - y) < EXPLOSION_RADIUS:
                other.hp -= 6
                other.hit_flash = 0.1
                if other.hp <= 0:
                    self.kill(other)
        if d < EXPLOSION_RADIUS and p.dash_timer <= 0:
            self.hurt(35 * (1 - 0.5 * d / EXPLOSION_RADIUS), x, y)

    def hurt(self, amount, sx, sy):
        p = self.player
        if self.state != "playing":
            return
        p.health -= amount
        p.invuln = 0.7
        self.hurt_flash = 0.4
        self.shake = max(self.shake, 10)
        self.combo = 0
        d = math.hypot(p.x - sx, p.y - sy) or 1
        self.slide(p, (p.x - sx) / d * 0.3, (p.y - sy) / d * 0.3)
        if p.health <= 0:
            self.game_over()

    def collect(self, pk):
        p = self.player
        if pk.kind == "health":
            p.health = min(p.max_health, p.health + 35)
            self.float_text("+HEALTH", (255, 110, 110), 28, 0, 40)
        elif pk.kind == "ammo":
            p.reserve += 36
            self.float_text("+AMMO", (255, 220, 90), 28, 0, 40)
        else:
            p.minigun_timer = 8.0
            self.float_text("MINIGUN!", (200, 140, 255), 40, 0, 40)

    def game_over(self):
        self.player.health = 0
        self.render_view()
        snap = pygame.transform.scale(self.view, (WIDTH, HEIGHT))
        try:
            snap = pygame.transform.grayscale(snap)
        except AttributeError:
            pass
        self.snapshot = snap
        if self.score > self.highscore:
            self.highscore = self.score
            self.new_record = True
            save_highscore(self.score)
        self.state = "gameover"
        capture_mouse(False)

    # ----- input

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            pygame.quit()
            raise SystemExit
        if event.type != pygame.KEYDOWN:
            return
        key = event.key
        if self.state in ("title", "gameover"):
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.reset()
                self.state = "playing"
                capture_mouse(True)
            elif key == pygame.K_ESCAPE:
                pygame.quit()
                raise SystemExit
        elif self.state == "playing":
            if key in (pygame.K_ESCAPE, pygame.K_p):
                self.state = "paused"
                capture_mouse(False)
            elif key == pygame.K_r:
                self.start_reload()
            elif key == pygame.K_SPACE:
                self.dash()
            elif key == pygame.K_f:
                self.freeze()
            elif key == pygame.K_q:
                self.throw_decoy()
        elif self.state == "paused":
            if key in (pygame.K_ESCAPE, pygame.K_p):
                self.state = "playing"
                capture_mouse(True)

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
        if self.state == "title":
            self.title_time += dt
            self.player.angle += 0.15 * dt
        elif self.state == "playing":
            self.update_playing(dt)

    def update_playing(self, dt):
        p = self.player
        self.time_alive += dt

        # Looking around
        rel_x = pygame.mouse.get_rel()[0]
        p.angle += rel_x * MOUSE_SENS
        keys = pygame.key.get_pressed()
        p.angle += (int(keys[pygame.K_RIGHT]) - int(keys[pygame.K_LEFT])) * TURN_SPEED * dt

        # Moving
        if p.dash_timer > 0:
            p.dash_timer -= dt
            self.slide(p, p.dash_dir[0] * 11 * dt, p.dash_dir[1] * 11 * dt)
        else:
            mx, my = self.move_input()
            if mx or my:
                length = math.hypot(mx, my)
                self.slide(p, mx / length * p.speed * dt, my / length * p.speed * dt)
                p.bob += dt * 10
        # Timers
        p.invuln = max(0, p.invuln - dt)
        p.dash_cooldown = max(0, p.dash_cooldown - dt)
        p.minigun_timer = max(0, p.minigun_timer - dt)
        p.recoil = max(0, p.recoil - dt * 8)
        p.flash = max(0, p.flash - dt)
        p.fire_timer -= dt
        self.freeze_cd = max(0, self.freeze_cd - dt)
        self.decoy_cd = max(0, self.decoy_cd - dt)
        self.frozen_timer = max(0, self.frozen_timer - dt)
        self.hurt_flash = max(0, self.hurt_flash - dt)
        self.hitmarker = max(0, self.hitmarker - dt)
        self.shake = max(0, self.shake - 40 * dt)
        self.banner_timer = max(0, self.banner_timer - dt)
        if self.decoy:
            self.decoy_timer -= dt
            if self.decoy_timer <= 0:
                self.decoy = None
                self.flow_timer = 0
        if self.combo_timer > 0:
            self.combo_timer -= dt
            if self.combo_timer <= 0:
                self.combo = 0

        # Reloading and shooting
        if p.reload_timer > 0:
            p.reload_timer -= dt
            if p.reload_timer <= 0:
                take = min(p.mag_size - p.mag, p.reserve)
                p.mag += take
                p.reserve -= take
        if pygame.mouse.get_pressed()[0] and p.fire_timer <= 0:
            if p.minigun_timer > 0 or (p.mag > 0 and p.reload_timer <= 0):
                self.shoot()
            elif p.mag == 0 and p.reserve == 0:
                p.fire_timer = 0.8
                self.float_text("OUT OF AMMO", (255, 80, 80), 22, 0, 80)
            else:
                self.start_reload()

        # Spawning
        self.spawn_timer -= dt
        alive = sum(1 for z in self.zombies if not z.dead)
        if self.to_spawn and self.spawn_timer <= 0 and alive < 30:
            self.spawn_zombie(self.to_spawn.pop())
            self.spawn_timer = max(0.3, 1.3 - self.wave * 0.08)

        # Zombie brains: follow the flow field to the player (or decoy)
        target = self.decoy or (p.x, p.y)
        self.flow_timer -= dt
        if self.flow is None or self.flow_timer <= 0:
            self.compute_flow(*target)
            self.flow_timer = 0.25
        frozen = self.frozen_timer > 0
        for z in self.zombies:
            z.hit_flash = max(0, z.hit_flash - dt)
            z.attack_cd = max(0, z.attack_cd - dt)
            if z.dead:
                z.dying -= dt
                continue
            if frozen:
                continue
            z.anim += dt * z.speed * 3
            wx, wy = self.next_waypoint(z, *target)
            dx, dy = wx - z.x, wy - z.y
            d = math.hypot(dx, dy)
            if d > 0.05:
                step = min(z.speed * dt, d)
                self.slide(z, dx / d * step, dy / d * step)
        # Keep zombies from standing inside each other
        live = [z for z in self.zombies if not z.dead]
        for i in range(len(live)):
            a = live[i]
            for j in range(i + 1, len(live)):
                b = live[j]
                dx, dy = b.x - a.x, b.y - a.y
                d = math.hypot(dx, dy)
                m = a.radius + b.radius
                if 0 < d < m:
                    push = (m - d) / 2
                    self.slide(a, -dx / d * push, -dy / d * push)
                    self.slide(b, dx / d * push, dy / d * push)

        # Zombie attacks
        for z in live:
            if self.state != "playing":
                break
            if z.dead or z.distance_to(p) > z.radius + p.radius + 0.15:
                continue
            if z.kind == "boomer" and not frozen:
                self.kill(z)
            elif not frozen and z.attack_cd <= 0 and p.invuln <= 0 and p.dash_timer <= 0:
                z.attack_cd = 0.9
                self.hurt(z.damage, z.x, z.y)
        self.zombies = [z for z in self.zombies if not z.dead or z.dying > 0]
        if self.state != "playing":
            return

        # Pickups, effects, floating text
        for pk in self.pickups:
            pk.life -= dt
            pk.bob += dt * 4
            if math.hypot(pk.x - p.x, pk.y - p.y) < 0.6:
                pk.life = 0
                self.collect(pk)
        self.pickups = [pk for pk in self.pickups if pk.life > 0]
        for e in self.effects:
            e.life -= dt
        self.effects = [e for e in self.effects if e.life > 0]
        for t in self.texts:
            t.y -= 50 * dt
            t.life -= dt
        self.texts = [t for t in self.texts if t.life > 0]

        # Wave cleared?
        if not self.to_spawn and not self.zombies:
            bonus = 500 * self.wave
            self.score += bonus
            p.health = min(p.max_health, p.health + 20)
            self.float_text(f"WAVE CLEARED  +{bonus}", (120, 255, 140), 36, 0, 120)
            self.next_wave()

    # ----- 3D rendering

    def render_view(self):
        p = self.player
        view = self.view
        bob = math.sin(p.bob) * 3 if self.state == "playing" else 0
        horizon = VIEW_H / 2 + bob
        view.blit(self.backdrop, (0, int(bob) - self.backdrop_extra))

        dirx, diry = math.cos(p.angle), math.sin(p.angle)
        plx, ply = -diry * PLANE_LEN, dirx * PLANE_LEN
        grid = self.grid
        zbuf = self.zbuf
        px, py = p.x, p.y
        ipx, ipy = int(px), int(py)

        # Walls: one ray per screen column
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
            tile = 0
            side = 0
            for _ in range(80):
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
            perp = (sdx - ddx) if side == 0 else (sdy - ddy)
            perp = max(perp, 0.02)
            zbuf[i] = perp
            wall_x = (py + perp * rdy) if side == 0 else (px + perp * rdx)
            wall_x -= math.floor(wall_x)
            tex_x = int(wall_x * TEX)
            if (side == 0 and rdx > 0) or (side == 1 and rdy < 0):
                tex_x = TEX - 1 - tex_x
            line_h = VIEW_H / perp
            y1 = horizon + line_h / 2
            y0 = y1 - line_h * WALL_H
            top = max(0.0, y0)
            bottom = min(float(VIEW_H), y1)
            h = int(math.ceil(bottom)) - int(top)
            if h <= 0:
                continue
            shade = min(SHADES - 1, int(perp * SHADE_PER_UNIT) + side)
            col = self.columns[tile][shade][tex_x]
            span = y1 - y0
            t0 = int((top - y0) / span * TEX_H)
            t1 = int(math.ceil((bottom - y0) / span * TEX_H))
            t0 = min(t0, TEX_H - 1)
            t1 = min(TEX_H, max(t0 + 1, t1))
            piece = col.subsurface((0, t0, 1, t1 - t0))
            view.blit(pygame.transform.scale(piece, (COL_W, h)), (i * COL_W, int(top)))

        # Sprites, drawn far-to-near and hidden behind walls with the z-buffer
        inv_det = 1.0 / (plx * diry - dirx * ply)
        sprites = []

        def add(x, y, img, world_h, lift=0.0, shade=True):
            rx, ry = x - px, y - py
            depth = inv_det * (-ply * rx + plx * ry)
            if depth < 0.2:
                return
            tx = inv_det * (diry * rx - dirx * ry)
            sprites.append((depth, tx, img, world_h, lift, shade))

        for pk in self.pickups:
            if pk.life < 3 and int(pk.life * 8) % 2 == 0:
                continue
            add(pk.x, pk.y, self.pickup_art[pk.kind], 0.35,
                0.15 + math.sin(pk.bob) * 0.05, False)
        if self.decoy:
            add(self.decoy[0], self.decoy[1], self.decoy_art,
                0.35 + abs(math.sin(self.decoy_timer * 10)) * 0.2, 0.05, False)
        frozen = self.frozen_timer > 0
        for z in self.zombies:
            art = self.zombie_art[z.kind]
            if z.dead:
                img = art["dead"]
                h = z.height * max(0.05, z.dying / 0.6)
            else:
                if z.hit_flash > 0:
                    img = art["flash"]
                elif frozen:
                    img = art["frozen"][int(z.anim) % 2]
                else:
                    img = art["walk"][int(z.anim) % 2]
                h = z.height
            add(z.x, z.y, img, h)
        for e in self.effects:
            grow = 0.4 + 0.6 * (1 - e.life / e.max_life)
            add(e.x, e.y, self.effect_art[e.kind], e.size * grow,
                e.lift - e.size * grow * 0.5 if e.kind != "explosion" else 0.0, False)

        sprites.sort(key=lambda s: -s[0])
        for depth, tx, img, world_h, lift, shade in sprites:
            unit = VIEW_H / depth
            h = int(world_h * unit)
            iw, ih = img.get_size()
            w = int(h * iw / ih)
            if w < 1 or h < 1 or h > VIEW_H * 4:
                continue
            screen_x = VIEW_W / 2 * (1 + tx / depth)
            left = int(screen_x - w / 2)
            bottom = horizon + unit / 2 - lift * unit
            top = int(bottom - h)
            c0 = max(0, left // COL_W)
            c1 = min(NUM_RAYS - 1, (left + w) // COL_W)
            if c0 > c1:
                continue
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
        if self.lightning > 0:
            v = int(90 * self.lightning / 0.18)
            view.fill((v, v, v + 10), special_flags=pygame.BLEND_RGB_ADD)
        if p.flash > 0:
            view.fill((40, 30, 10), special_flags=pygame.BLEND_RGB_ADD)

    # ----- 2D overlays

    def draw_rain(self):
        for x, y, s in self.rain:
            pygame.draw.line(screen, (80, 90, 110), (x + 3, y - 18), (x, y), 1)

    def draw_gun(self):
        p = self.player
        bx = math.sin(p.bob) * 14
        by = abs(math.cos(p.bob)) * 10 + p.recoil * 40
        cx = WIDTH // 2 + 90 + bx
        base = HEIGHT + by
        skin = (190, 150, 120)
        if p.minigun_timer > 0:
            for i in range(-2, 3):
                screen.fill((70, 70, 80), (cx + i * 13 - 5, base - 300, 10, 220))
            screen.fill((30, 30, 34), (cx - 40, base - 300, 80, 14))
            pygame.draw.rect(screen, (90, 50, 140), (cx - 60, base - 140, 120, 140), border_radius=12)
            pygame.draw.rect(screen, skin, (cx - 90, base - 70, 50, 70), border_radius=10)
            tip = (cx, base - 305)
        else:
            pygame.draw.polygon(screen, skin, [(cx - 70, base), (cx - 30, base - 140),
                                               (cx + 30, base - 140), (cx + 60, base)])
            pygame.draw.rect(screen, (34, 34, 38), (cx - 22, base - 260, 44, 170), border_radius=4)
            pygame.draw.rect(screen, (55, 55, 62), (cx - 18, base - 256, 36, 120), border_radius=3)
            screen.fill((20, 20, 22), (cx - 4, base - 268, 8, 12))
            pygame.draw.polygon(screen, skin, [(cx - 30, base - 150), (cx - 34, base - 110),
                                               (cx + 34, base - 110), (cx + 30, base - 150)])
            tip = (cx, base - 270)
        if p.flash > 0:
            pygame.draw.polygon(screen, (255, 200, 60), star_points(tip[0], tip[1] - 20, 55, 22))
            pygame.draw.circle(screen, (255, 255, 220), (int(tip[0]), int(tip[1] - 20)), 16)

    def draw_radar(self):
        p = self.player
        r = self.radar_r
        radar = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
        radar.fill((20, 22, 28, 255))
        radar.blit(self.minimap, (int(r - p.x * 6), int(r - p.y * 6)))
        for pk in self.pickups:
            pygame.draw.circle(radar, PICKUP_COLORS[pk.kind][0],
                               (int(r + (pk.x - p.x) * 6), int(r + (pk.y - p.y) * 6)), 3)
        for z in self.zombies:
            if not z.dead:
                color = (255, 150, 40) if z.kind == "boomer" else (230, 40, 40)
                pygame.draw.circle(radar, color, (int(r + (z.x - p.x) * 6),
                                                  int(r + (z.y - p.y) * 6)),
                                   4 if z.kind == "brute" else 3)
        if self.decoy:
            pygame.draw.circle(radar, (255, 120, 40), (int(r + (self.decoy[0] - p.x) * 6),
                                                       int(r + (self.decoy[1] - p.y) * 6)), 4, 1)
        a = p.angle
        pts = [(r + math.cos(a) * 9, r + math.sin(a) * 9),
               (r + math.cos(a + 2.5) * 7, r + math.sin(a + 2.5) * 7),
               (r + math.cos(a - 2.5) * 7, r + math.sin(a - 2.5) * 7)]
        pygame.draw.polygon(radar, (255, 255, 255), pts)
        radar.blit(self.radar_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        x, y = 24, HEIGHT - r * 2 - 50
        screen.blit(radar, (x, y))
        pygame.draw.circle(screen, (0, 0, 0), (x + r, y + r), r, 4)
        # Health bar under the radar
        bar = pygame.Rect(x, y + r * 2 + 12, r * 2, 12)
        pygame.draw.rect(screen, (20, 50, 20), bar)
        frac = clamp(p.health / p.max_health, 0, 1)
        color = (80, 200, 90) if frac > 0.3 else (220, 50, 40)
        pygame.draw.rect(screen, color, (bar.x, bar.y, int(bar.width * frac), bar.height))
        pygame.draw.rect(screen, (0, 0, 0), bar, 2)

    def draw_ability(self, x, key, name, cooldown, total, active):
        rect = pygame.Rect(x, HEIGHT - 58, 120, 42)
        ready = cooldown <= 0
        pygame.draw.rect(screen, (15, 15, 20), rect, border_radius=8)
        if not ready:
            fill = rect.copy()
            fill.width = int(rect.width * (1 - cooldown / total))
            pygame.draw.rect(screen, (50, 50, 60), fill, border_radius=8)
        border = (255, 220, 80) if active else ((120, 220, 120) if ready else (70, 70, 80))
        pygame.draw.rect(screen, border, rect, 2, border_radius=8)
        draw_text(screen, key, small_font, 14, (200, 200, 200), topleft=(x + 8, HEIGHT - 52))
        draw_text(screen, name, hud_font, 18, (255, 255, 255) if ready else (140, 140, 150),
                  topleft=(x + 8, HEIGHT - 36))

    def draw_hud(self):
        p = self.player
        draw_text(screen, f"{self.score:,}", hud_font, 36, (255, 255, 255), topleft=(20, 16))
        draw_text(screen, f"BEST {max(self.highscore, self.score):,}", small_font, 16,
                  (170, 170, 180), topleft=(22, 58))
        left = sum(1 for z in self.zombies if not z.dead) + len(self.to_spawn)
        draw_text(screen, f"WAVE {self.wave}", hud_font, 30, (255, 255, 255),
                  center=(WIDTH // 2, 30))
        draw_text(screen, f"{left} infected left", small_font, 16, (200, 200, 200),
                  center=(WIDTH // 2, 58))
        level = self.threat_level()
        for i in range(5):
            cx = WIDTH - 30 - (4 - i) * 34
            pts = star_points(cx, 32, 14, 6)
            if i < level:
                flash = level == 5 and int(self.time_alive * 4) % 2 == 0
                pygame.draw.polygon(screen, (255, 255, 255) if flash else (255, 210, 60), pts)
            pygame.draw.polygon(screen, (30, 30, 30), pts, 2)
        if self.multiplier() > 1:
            draw_text(screen, f"x{self.multiplier()} COMBO", hud_font, 26,
                      (255, 200, 60), topright=(WIDTH - 20, 56))
        if p.minigun_timer > 0:
            draw_text(screen, f"MINIGUN {p.minigun_timer:.1f}s", hud_font, 30,
                      (200, 140, 255), bottomright=(WIDTH - 20, HEIGHT - 20))
        else:
            ammo_color = (255, 90, 90) if p.mag <= 3 else (255, 255, 255)
            draw_text(screen, f"{p.mag} / {p.reserve}", hud_font, 34, ammo_color,
                      bottomright=(WIDTH - 20, HEIGHT - 20))
        if p.reload_timer > 0:
            draw_text(screen, "RELOADING", small_font, 16, (255, 220, 120),
                      bottomright=(WIDTH - 20, HEIGHT - 62))
        x0 = WIDTH // 2 - 195
        self.draw_ability(x0, "SPACE", "DASH", p.dash_cooldown, DASH_COOLDOWN, p.dash_timer > 0)
        self.draw_ability(x0 + 135, "F", "FREEZE", self.freeze_cd, FREEZE_COOLDOWN,
                          self.frozen_timer > 0)
        self.draw_ability(x0 + 270, "Q", "DECOY", self.decoy_cd, DECOY_COOLDOWN,
                          self.decoy is not None)
        self.draw_radar()
        for t in self.texts:
            draw_text(screen, t.text, hud_font, t.size,
                      mix((0, 0, 0), t.color, clamp(t.life * 1.5, 0, 1)),
                      center=(int(t.x), int(t.y)))
        if self.banner_timer > 0:
            fade = clamp(self.banner_timer, 0, 1)
            draw_text(screen, f"WAVE {self.wave}", title_font, 110,
                      mix((0, 0, 0), (230, 50, 40), fade), center=(WIDTH // 2, HEIGHT // 2 - 120))
            tips = {2: "Runners incoming. They are fast.",
                    3: "Brutes have joined the horde. Aim for the big ones.",
                    4: "Orange ones explode. Use that."}
            draw_text(screen, tips.get(self.wave, "Survive."), small_font, 20,
                      mix((0, 0, 0), (230, 230, 230), fade), center=(WIDTH // 2, HEIGHT // 2 - 50))
        # Crosshair
        cx, cy = WIDTH // 2, HEIGHT // 2
        color = (255, 60, 60) if self.hitmarker > 0 else (255, 255, 255)
        for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            pygame.draw.line(screen, color, (cx + dx * 6, cy + dy * 6),
                             (cx + dx * 16, cy + dy * 16), 2)
        if self.hitmarker > 0:
            for dx, dy in [(1, 1), (-1, 1), (1, -1), (-1, -1)]:
                pygame.draw.line(screen, color, (cx + dx * 8, cy + dy * 8),
                                 (cx + dx * 14, cy + dy * 14), 2)

    def draw_title(self):
        self.render_view()
        pygame.transform.scale(self.view, (WIDTH, HEIGHT), screen)
        self.overlay.fill((0, 0, 0, 110))
        screen.blit(self.overlay, (0, 0))
        self.draw_rain()
        draw_text(screen, "K'TAH 3D", title_font, 140, (210, 40, 35), center=(WIDTH // 2, 190))
        draw_text(screen, "D E A D   C I T Y", hud_font, 34, (230, 230, 230),
                  center=(WIDTH // 2, 290))
        lines = [
            "MOUSE  look        WASD  move         CLICK  shoot",
            "SPACE  dash        R  reload          F  freeze horde",
            "Q  throw decoy flare                  P  pause",
        ]
        for i, line in enumerate(lines):
            draw_text(screen, line, small_font, 18, (200, 200, 210),
                      center=(WIDTH // 2, 400 + i * 30))
        pulse = int(160 + 95 * abs(math.sin(self.title_time * 3)))
        draw_text(screen, "PRESS ENTER", hud_font, 36, (pulse, pulse, pulse),
                  center=(WIDTH // 2, 550))
        if self.highscore:
            draw_text(screen, f"BEST SCORE  {self.highscore:,}", small_font, 18,
                      (255, 210, 60), center=(WIDTH // 2, 610))

    def draw_gameover(self):
        screen.blit(self.snapshot, (0, 0))
        self.overlay.fill((0, 0, 0, 120))
        screen.blit(self.overlay, (0, 0))
        self.draw_rain()
        draw_text(screen, "WASTED", title_font, 140, (200, 30, 30),
                  center=(WIDTH // 2, HEIGHT // 2 - 120))
        minutes, seconds = divmod(int(self.time_alive), 60)
        stats = [f"SCORE  {self.score:,}",
                 f"WAVE  {self.wave}     KILLS  {self.kills}     TIME  {minutes}:{seconds:02d}"]
        for i, line in enumerate(stats):
            draw_text(screen, line, hud_font, 30, (240, 240, 240),
                      center=(WIDTH // 2, HEIGHT // 2 + i * 44))
        if self.new_record:
            draw_text(screen, "NEW HIGH SCORE!", hud_font, 30, (255, 210, 60),
                      center=(WIDTH // 2, HEIGHT // 2 + 100))
        draw_text(screen, "ENTER to try again     ESC to quit", small_font, 20,
                  (200, 200, 200), center=(WIDTH // 2, HEIGHT // 2 + 160))

    def draw(self):
        if self.state == "title":
            self.draw_title()
            return
        if self.state == "gameover":
            self.draw_gameover()
            return
        self.render_view()
        screen.fill((0, 0, 0))
        ox = int(random.uniform(-self.shake, self.shake))
        oy = int(random.uniform(-self.shake, self.shake))
        if ox or oy:
            screen.blit(pygame.transform.scale(self.view, (WIDTH, HEIGHT)), (ox, oy))
        else:
            pygame.transform.scale(self.view, (WIDTH, HEIGHT), screen)
        self.draw_rain()
        self.draw_gun()
        if self.hurt_flash > 0:
            self.overlay.fill((200, 0, 0, int(150 * self.hurt_flash / 0.4)))
            screen.blit(self.overlay, (0, 0))
        self.draw_hud()
        if self.state == "paused":
            self.overlay.fill((0, 0, 0, 150))
            screen.blit(self.overlay, (0, 0))
            draw_text(screen, "PAUSED", title_font, 110, (255, 255, 255),
                      center=(WIDTH // 2, HEIGHT // 2 - 20))
            draw_text(screen, "P or ESC to resume", small_font, 20, (200, 200, 200),
                      center=(WIDTH // 2, HEIGHT // 2 + 50))


game = Game()

while True:
    dt = min(clock.tick(60) / 1000, 0.05)
    for event in pygame.event.get():
        game.handle_event(event)
    game.update(dt)
    game.draw()
    pygame.display.flip()
