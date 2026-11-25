"""K'tah: Dead City -- an upgraded take on the CMSI 1010 K'tah lab.

Controls
  WASD / Arrows : move              Mouse      : aim
  Left click    : shoot (hold)      R          : reload
  Space         : dash (i-frames)   F          : freeze zombies
  Q             : throw decoy flare at the mouse
  P / Esc       : pause             Enter      : start / restart
"""
import math
import os
import random
from dataclasses import dataclass

import pygame
import pygame.freetype

pygame.init()
WIDTH, HEIGHT = 1024, 768
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("K'tah: Dead City")
clock = pygame.time.Clock()
title_font = pygame.freetype.SysFont('impact,arialblack,arial', 120)
hud_font = pygame.freetype.SysFont('impact,arialblack,arial', 28)
small_font = pygame.freetype.SysFont('consolas,couriernew,arial', 18)

HIGHSCORE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ktah2_highscore.txt")

ZOMBIE_TYPES = {
    "walker": dict(radius=18, speed=70, hp=2, damage=12, points=100,
                   color=(80, 200, 60)),
    "runner": dict(radius=13, speed=165, hp=1, damage=8, points=150,
                   color=(190, 230, 60)),
    "brute": dict(radius=32, speed=45, hp=12, damage=30, points=500,
                  color=(60, 120, 50)),
    "boomer": dict(radius=22, speed=85, hp=3, damage=0, points=250,
                   color=(235, 140, 40)),
}

FREEZE_TIME, FREEZE_COOLDOWN = 4.0, 15.0
DECOY_TIME, DECOY_COOLDOWN = 5.0, 12.0
DASH_TIME, DASH_COOLDOWN = 0.16, 1.4


# ---------------------------------------------------------------- helpers

def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def mix(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def darken(c, f):
    return tuple(int(v * f) for v in c)


def segment_distance(px, py, ax, ay, bx, by):
    """Distance from point P to the segment AB (so fast bullets can't skip
    over thin zombies)."""
    abx, aby = bx - ax, by - ay
    length_sq = abx * abx + aby * aby
    if length_sq == 0:
        return math.hypot(px - ax, py - ay)
    t = clamp(((px - ax) * abx + (py - ay) * aby) / length_sq, 0, 1)
    return math.hypot(px - (ax + t * abx), py - (ay + t * aby))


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


def make_background():
    bg = pygame.Surface((WIDTH, HEIGHT))
    bg.fill((32, 34, 38))
    rng = random.Random(1010)
    for _ in range(2500):
        s = rng.randint(26, 44)
        bg.fill((s, s + 1, s + 4), (rng.randrange(WIDTH), rng.randrange(HEIGHT),
                                    rng.randint(2, 5), rng.randint(2, 5)))
    # Parking lot lines in the four corner blocks
    for qx, qy in [(0, 0), (1, 0), (0, 1), (1, 1)]:
        x0 = 60 + qx * (WIDTH // 2 + 40)
        y0 = 70 + qy * (HEIGHT // 2 + 40)
        for i in range(7):
            bg.fill((95, 95, 100), (x0 + i * 50, y0, 3, 70))
            bg.fill((95, 95, 100), (x0 + i * 50, y0 + 150, 3, 70))
    # Roads
    road = (46, 47, 52)
    bg.fill(road, (0, HEIGHT // 2 - 70, WIDTH, 140))
    bg.fill(road, (WIDTH // 2 - 70, 0, 140, HEIGHT))
    curb = (85, 85, 90)
    for rect in [(0, HEIGHT // 2 - 74, WIDTH, 4), (0, HEIGHT // 2 + 70, WIDTH, 4),
                 (WIDTH // 2 - 74, 0, 4, HEIGHT), (WIDTH // 2 + 70, 0, 4, HEIGHT)]:
        bg.fill(curb, rect)
    bg.fill(road, (WIDTH // 2 - 70, HEIGHT // 2 - 74, 140, 148))
    for x in range(0, WIDTH, 60):
        if abs(x + 16 - WIDTH // 2) > 130:
            bg.fill((200, 170, 40), (x, HEIGHT // 2 - 2, 32, 4))
    for y in range(0, HEIGHT, 60):
        if abs(y + 16 - HEIGHT // 2) > 130:
            bg.fill((200, 170, 40), (WIDTH // 2 - 2, y, 4, 32))
    # Crosswalks
    for i in range(-56, 57, 16):
        bg.fill((150, 150, 150), (WIDTH // 2 - 112, HEIGHT // 2 + i - 4, 30, 8))
        bg.fill((150, 150, 150), (WIDTH // 2 + 82, HEIGHT // 2 + i - 4, 30, 8))
        bg.fill((150, 150, 150), (WIDTH // 2 + i - 4, HEIGHT // 2 - 112, 8, 30))
        bg.fill((150, 150, 150), (WIDTH // 2 + i - 4, HEIGHT // 2 + 82, 8, 30))
    # Cracks, puddles and old stains
    for _ in range(25):
        x, y = rng.randrange(WIDTH), rng.randrange(HEIGHT)
        for _ in range(4):
            nx, ny = x + rng.randint(-30, 30), y + rng.randint(-30, 30)
            pygame.draw.line(bg, (22, 23, 26), (x, y), (nx, ny), 2)
            x, y = nx, ny
    for _ in range(10):
        w, h = rng.randint(40, 110), rng.randint(20, 50)
        pygame.draw.ellipse(bg, (26, 30, 40), (rng.randrange(WIDTH),
                                               rng.randrange(HEIGHT), w, h))
    for _ in range(12):
        pygame.draw.circle(bg, (36, 30, 30), (rng.randrange(WIDTH),
                                              rng.randrange(HEIGHT)),
                           rng.randint(6, 18))
    return bg


def make_vignette():
    """A big dark mask with a clear hole in the middle. It follows the
    player, so the city edges stay dark and zombies come out of the
    shadows."""
    v = pygame.Surface((WIDTH * 2, HEIGHT * 2), pygame.SRCALPHA)
    darkest = 190
    v.fill((0, 4, 10, darkest))
    radius = 620
    for r in range(radius, 0, -6):
        alpha = int(darkest * (r / radius) ** 2)
        pygame.draw.circle(v, (0, 4, 10, alpha), (WIDTH, HEIGHT), r)
    return v


# ---------------------------------------------------------------- classes

@dataclass
class Agent:
    x: float
    y: float
    radius: int
    speed: float
    color: tuple

    def draw(self, surf):
        pygame.draw.circle(surf, self.color, (int(self.x), int(self.y)),
                           self.radius)

    def move_towards(self, target, dt):
        dx = target[0] - self.x
        dy = target[1] - self.y
        distance = math.hypot(dx, dy)
        if distance > 3.0:
            step = min(self.speed * dt, distance)
            self.x += (dx / distance) * step
            self.y += (dy / distance) * step

    def is_collided_with(self, other):
        distance = math.hypot(self.x - other.x, self.y - other.y)
        return distance < (self.radius + other.radius)


@dataclass
class Player(Agent):
    x: float = WIDTH / 2
    y: float = HEIGHT / 2
    radius: int = 16
    speed: float = 260
    color: tuple = (200, 200, 255)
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
    angle: float = 0

    def draw(self, surf):
        x, y = int(self.x), int(self.y)
        gun_len = 34 if self.minigun_timer > 0 else 28
        gun_end = (self.x + math.cos(self.angle) * gun_len,
                   self.y + math.sin(self.angle) * gun_len)
        gun_color = (150, 90, 220) if self.minigun_timer > 0 else (30, 30, 34)
        pygame.draw.line(surf, gun_color, (x, y), gun_end, 8)
        blink = self.invuln > 0 and int(self.invuln * 20) % 2 == 0
        body = (255, 255, 255) if blink else self.color
        pygame.draw.circle(surf, (20, 20, 45), (x, y), self.radius + 3)
        pygame.draw.circle(surf, body, (x, y), self.radius)
        hx = self.x + math.cos(self.angle) * 6
        hy = self.y + math.sin(self.angle) * 6
        pygame.draw.circle(surf, (90, 90, 140), (int(hx), int(hy)), 6)

    def teleport(self, pos):
        self.x, self.y = pos


@dataclass
class Zombie(Agent):
    kind: str = "walker"
    hp: float = 2
    max_hp: float = 2
    damage: float = 10
    points: int = 100
    facing: float = 0
    wobble: float = 0
    hit_flash: float = 0
    dead: bool = False


@dataclass
class Bullet:
    x: float
    y: float
    vx: float
    vy: float
    life: float = 0.6


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    color: tuple
    size: float
    max_life: float = 0

    def __post_init__(self):
        self.max_life = self.life


@dataclass
class Pickup:
    x: float
    y: float
    kind: str
    life: float = 12.0
    bob: float = 0


@dataclass
class FloatText:
    x: float
    y: float
    text: str
    color: tuple
    life: float = 1.0
    size: int = 22


PICKUP_STYLE = {
    "health": ((230, 50, 60), "+"),
    "ammo": ((230, 190, 50), "A"),
    "minigun": ((160, 90, 240), "M"),
}


def make_zombie(kind, wave):
    t = ZOMBIE_TYPES[kind]
    side = random.randint(0, 3)
    if side == 0:
        x, y = random.uniform(0, WIDTH), -40
    elif side == 1:
        x, y = WIDTH + 40, random.uniform(0, HEIGHT)
    elif side == 2:
        x, y = random.uniform(0, WIDTH), HEIGHT + 40
    else:
        x, y = -40, random.uniform(0, HEIGHT)
    scale = 1 + 0.04 * (wave - 1)
    hp = t["hp"] + (0 if kind == "runner" else (wave - 1) // 4)
    return Zombie(x=x, y=y, radius=t["radius"],
                  speed=t["speed"] * scale * random.uniform(0.85, 1.15),
                  color=t["color"], kind=kind, hp=hp, max_hp=hp,
                  damage=t["damage"], points=t["points"],
                  wobble=random.uniform(0, 6.28))


# ---------------------------------------------------------------- game

class Game:
    def __init__(self):
        self.base_bg = make_background()
        self.vignette = make_vignette()
        self.world = pygame.Surface((WIDTH, HEIGHT))
        self.overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.highscore = load_highscore()
        self.rain = [[random.uniform(0, WIDTH), random.uniform(0, HEIGHT),
                      random.uniform(500, 800)] for _ in range(140)]
        self.state = "title"
        self.title_time = 0
        self.reset()

    # ----- setup

    def reset(self):
        self.bg = self.base_bg.copy()
        self.player = Player()
        self.zombies, self.bullets, self.particles = [], [], []
        self.pickups, self.texts = [], []
        self.score = self.kills = self.wave = 0
        self.combo, self.combo_timer = 0, 0
        self.to_spawn, self.spawn_timer = [], 0
        self.banner_timer = 0
        self.frozen_timer = self.freeze_cd = 0
        self.decoy, self.decoy_timer, self.decoy_cd = None, 0, 0
        self.shake = self.hurt_flash = 0
        self.time_alive = 0
        self.new_record = False
        self.snapshot = None
        self.next_wave()

    def next_wave(self):
        self.wave += 1
        count = 6 + self.wave * 3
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

    # ----- effects

    def burst(self, x, y, color, count, speed, size, life=0.6):
        for _ in range(count):
            a = random.uniform(0, math.tau)
            s = random.uniform(speed * 0.3, speed)
            self.particles.append(Particle(
                x, y, math.cos(a) * s, math.sin(a) * s,
                random.uniform(life * 0.5, life),
                mix(color, (0, 0, 0), random.uniform(0, 0.4)),
                random.uniform(size * 0.5, size)))

    def splat(self, x, y, color, size):
        dark = darken(color, 0.35)
        for _ in range(8):
            ox, oy = random.gauss(0, size * 0.6), random.gauss(0, size * 0.6)
            pygame.draw.circle(self.bg, dark, (int(x + ox), int(y + oy)),
                               random.randint(max(2, size // 5), max(3, size // 2)))

    def float_text(self, x, y, text, color, size=22):
        self.texts.append(FloatText(x, y, text, color, 1.0, size))

    # ----- actions

    def shoot(self):
        p = self.player
        minigun = p.minigun_timer > 0
        if not minigun:
            p.mag -= 1
        p.fire_timer = 0.06 if minigun else 0.15
        spread = 0.09 if minigun else 0.04
        a = p.angle + random.uniform(-spread, spread)
        gx = p.x + math.cos(p.angle) * 30
        gy = p.y + math.sin(p.angle) * 30
        self.bullets.append(Bullet(gx, gy, math.cos(a) * 1200,
                                   math.sin(a) * 1200))
        self.burst(gx, gy, (255, 220, 120), 4, 160, 4, 0.12)
        self.shake = max(self.shake, 3)
        if p.mag == 0 and p.reserve > 0:
            self.start_reload()

    def start_reload(self):
        p = self.player
        if p.reload_timer <= 0 and p.mag < p.mag_size and p.reserve > 0:
            p.reload_timer = 1.1

    def dash(self):
        p = self.player
        if p.dash_cooldown > 0:
            return
        dx, dy = self.move_input()
        if dx == 0 and dy == 0:
            dx, dy = math.cos(p.angle), math.sin(p.angle)
        length = math.hypot(dx, dy)
        p.dash_dir = (dx / length, dy / length)
        p.dash_timer = DASH_TIME
        p.dash_cooldown = DASH_COOLDOWN
        p.invuln = max(p.invuln, 0.25)

    def freeze(self):
        if self.freeze_cd <= 0:
            self.frozen_timer = FREEZE_TIME
            self.freeze_cd = FREEZE_COOLDOWN
            self.float_text(self.player.x, self.player.y - 30, "FREEZE!",
                            (150, 210, 255), 30)

    def throw_decoy(self):
        if self.decoy_cd <= 0:
            self.decoy = pygame.mouse.get_pos()
            self.decoy_timer = DECOY_TIME
            self.decoy_cd = DECOY_COOLDOWN

    def kill(self, z):
        if z.dead:
            return
        z.dead = True
        self.kills += 1
        self.combo += 1
        self.combo_timer = 2.5
        pts = z.points * self.multiplier()
        self.score += pts
        self.float_text(z.x, z.y - z.radius, f"+{pts}", (255, 240, 160))
        self.splat(z.x, z.y, z.color, z.radius)
        self.burst(z.x, z.y, z.color, 12 + z.radius // 2, 260, 5)
        self.shake = max(self.shake, 8 if z.kind == "brute" else 2)
        r = random.random()
        if r < 0.07:
            self.pickups.append(Pickup(z.x, z.y, "health"))
        elif r < 0.16:
            self.pickups.append(Pickup(z.x, z.y, "ammo"))
        elif r < 0.185:
            self.pickups.append(Pickup(z.x, z.y, "minigun"))
        if z.kind == "boomer":
            self.explode(z.x, z.y)

    def explode(self, x, y):
        blast = 120
        self.burst(x, y, (255, 160, 40), 45, 420, 9, 0.7)
        self.burst(x, y, (90, 90, 90), 20, 180, 12, 1.0)
        pygame.draw.circle(self.bg, (20, 18, 16), (int(x), int(y)), 50)
        self.shake = max(self.shake, 16)
        self.float_text(x, y - 40, "BOOM!", (255, 150, 40), 34)
        for other in self.zombies:
            if not other.dead and math.hypot(other.x - x, other.y - y) < blast + other.radius:
                other.hp -= 6
                other.hit_flash = 0.1
                if other.hp <= 0:
                    self.kill(other)
        p = self.player
        d = math.hypot(p.x - x, p.y - y)
        if d < blast and p.dash_timer <= 0:
            self.hurt(30 * (1 - 0.5 * d / blast), x, y)

    def hurt(self, amount, sx, sy):
        p = self.player
        p.health -= amount
        p.invuln = 0.7
        self.hurt_flash = 0.35
        self.shake = max(self.shake, 10)
        self.combo = 0
        d = math.hypot(p.x - sx, p.y - sy) or 1
        p.x += (p.x - sx) / d * 40
        p.y += (p.y - sy) / d * 40
        self.burst(p.x, p.y, (200, 30, 30), 14, 220, 5)
        if p.health <= 0:
            self.game_over()

    def collect(self, pk):
        p = self.player
        if pk.kind == "health":
            p.health = min(p.max_health, p.health + 35)
            self.float_text(pk.x, pk.y, "+HEALTH", (255, 110, 110))
        elif pk.kind == "ammo":
            p.reserve += 36
            self.float_text(pk.x, pk.y, "+AMMO", (255, 220, 90))
        else:
            p.minigun_timer = 8.0
            self.float_text(pk.x, pk.y, "MINIGUN!", (200, 140, 255), 34)
        color = PICKUP_STYLE[pk.kind][0]
        self.burst(pk.x, pk.y, color, 16, 200, 4)

    def game_over(self):
        self.player.health = 0
        self.draw_world()
        snap = self.world.copy()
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
        pygame.mouse.set_visible(True)

    # ----- input

    def move_input(self):
        keys = pygame.key.get_pressed()
        dx = int(keys[pygame.K_d] or keys[pygame.K_RIGHT]) - \
            int(keys[pygame.K_a] or keys[pygame.K_LEFT])
        dy = int(keys[pygame.K_s] or keys[pygame.K_DOWN]) - \
            int(keys[pygame.K_w] or keys[pygame.K_UP])
        return dx, dy

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            pygame.quit()
            raise SystemExit
        if event.type != pygame.KEYDOWN:
            return
        key = event.key
        if self.state == "title":
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.reset()
                self.state = "playing"
                pygame.mouse.set_visible(False)
            elif key == pygame.K_ESCAPE:
                pygame.quit()
                raise SystemExit
        elif self.state == "playing":
            if key in (pygame.K_ESCAPE, pygame.K_p):
                self.state = "paused"
                pygame.mouse.set_visible(True)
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
                pygame.mouse.set_visible(False)
        elif self.state == "gameover":
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.reset()
                self.state = "playing"
                pygame.mouse.set_visible(False)
            elif key == pygame.K_ESCAPE:
                pygame.quit()
                raise SystemExit

    # ----- update

    def update(self, dt):
        for drop in self.rain:
            drop[1] += drop[2] * dt
            drop[0] += drop[2] * 0.25 * dt
            if drop[1] > HEIGHT:
                drop[1] -= HEIGHT + 20
                drop[0] = random.uniform(-200, WIDTH)
        if self.state == "title":
            self.title_time += dt
        elif self.state == "playing":
            self.update_playing(dt)

    def update_playing(self, dt):
        p = self.player
        self.time_alive += dt

        # Player movement and aiming
        mx, my = pygame.mouse.get_pos()
        p.angle = math.atan2(my - p.y, mx - p.x)
        if p.dash_timer > 0:
            p.dash_timer -= dt
            p.x += p.dash_dir[0] * 950 * dt
            p.y += p.dash_dir[1] * 950 * dt
            self.particles.append(Particle(p.x, p.y, 0, 0, 0.25,
                                           (120, 120, 200), p.radius))
        else:
            dx, dy = self.move_input()
            if dx or dy:
                length = math.hypot(dx, dy)
                p.x += dx / length * p.speed * dt
                p.y += dy / length * p.speed * dt
        p.x = clamp(p.x, p.radius, WIDTH - p.radius)
        p.y = clamp(p.y, p.radius, HEIGHT - p.radius)

        # Timers
        p.invuln = max(0, p.invuln - dt)
        p.dash_cooldown = max(0, p.dash_cooldown - dt)
        p.minigun_timer = max(0, p.minigun_timer - dt)
        p.fire_timer -= dt
        self.freeze_cd = max(0, self.freeze_cd - dt)
        self.decoy_cd = max(0, self.decoy_cd - dt)
        self.frozen_timer = max(0, self.frozen_timer - dt)
        self.hurt_flash = max(0, self.hurt_flash - dt)
        self.shake = max(0, self.shake - 40 * dt)
        self.banner_timer = max(0, self.banner_timer - dt)
        if self.decoy:
            self.decoy_timer -= dt
            if random.random() < 0.6:
                self.burst(self.decoy[0], self.decoy[1], (255, 90, 40), 1, 90, 3, 0.4)
            if self.decoy_timer <= 0:
                self.decoy = None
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
                p.fire_timer = 0.6
                self.float_text(p.x, p.y - 30, "OUT OF AMMO", (255, 80, 80), 18)
            else:
                self.start_reload()

        # Spawning
        self.spawn_timer -= dt
        if self.to_spawn and self.spawn_timer <= 0 and len(self.zombies) < 40:
            self.zombies.append(make_zombie(self.to_spawn.pop(), self.wave))
            self.spawn_timer = max(0.25, 1.2 - self.wave * 0.08)

        # Bullets
        for b in self.bullets:
            ox, oy = b.x, b.y
            b.x += b.vx * dt
            b.y += b.vy * dt
            b.life -= dt
            for z in self.zombies:
                if z.dead:
                    continue
                if segment_distance(z.x, z.y, ox, oy, b.x, b.y) < z.radius:
                    b.life = 0
                    z.hp -= 1
                    z.hit_flash = 0.08
                    knock = 220 / z.radius
                    z.x += b.vx / 1200 * knock
                    z.y += b.vy / 1200 * knock
                    self.burst(b.x, b.y, z.color, 5, 180, 4, 0.35)
                    if z.hp <= 0:
                        self.kill(z)
                    break
        self.bullets = [b for b in self.bullets if b.life > 0 and
                        -20 < b.x < WIDTH + 20 and -20 < b.y < HEIGHT + 20]

        # Zombies chase the decoy if there is one, otherwise the player
        target = self.decoy or (p.x, p.y)
        for z in self.zombies:
            z.hit_flash = max(0, z.hit_flash - dt)
            if self.frozen_timer <= 0:
                z.wobble += dt * 6
                z.move_towards(target, dt)
                z.facing = math.atan2(target[1] - z.y, target[0] - z.x)
        # Keep zombies from stacking on top of each other
        zs = self.zombies
        for i in range(len(zs)):
            a = zs[i]
            for j in range(i + 1, len(zs)):
                b = zs[j]
                dx, dy = b.x - a.x, b.y - a.y
                d = math.hypot(dx, dy)
                m = a.radius + b.radius
                if 0 < d < m:
                    push = (m - d) / 2
                    a.x -= dx / d * push
                    a.y -= dy / d * push
                    b.x += dx / d * push
                    b.y += dy / d * push

        # Zombie contact
        for z in self.zombies:
            if z.dead or self.state != "playing":
                continue
            if p.is_collided_with(z):
                if z.kind == "boomer" and self.frozen_timer <= 0:
                    self.kill(z)
                elif p.invuln <= 0 and p.dash_timer <= 0:
                    self.hurt(z.damage, z.x, z.y)
        self.zombies = [z for z in self.zombies if not z.dead]
        if self.state != "playing":
            return

        # Pickups
        for pk in self.pickups:
            pk.life -= dt
            pk.bob += dt * 4
            if math.hypot(pk.x - p.x, pk.y - p.y) < p.radius + 14:
                pk.life = 0
                self.collect(pk)
        self.pickups = [pk for pk in self.pickups if pk.life > 0]

        # Particles and floating text
        for pt in self.particles:
            pt.x += pt.vx * dt
            pt.y += pt.vy * dt
            pt.vx *= 0.9
            pt.vy *= 0.9
            pt.life -= dt
        self.particles = [pt for pt in self.particles if pt.life > 0]
        for t in self.texts:
            t.y -= 40 * dt
            t.life -= dt
        self.texts = [t for t in self.texts if t.life > 0]

        # Wave cleared?
        if not self.to_spawn and not self.zombies:
            bonus = 500 * self.wave
            self.score += bonus
            p.health = min(p.max_health, p.health + 20)
            self.float_text(WIDTH / 2, HEIGHT / 2 + 60,
                            f"WAVE CLEARED  +{bonus}", (120, 255, 140), 34)
            self.next_wave()

    # ----- drawing

    def draw_zombie(self, surf, z):
        frozen = self.frozen_timer > 0
        col = mix(z.color, (150, 210, 255), 0.6) if frozen else z.color
        if z.hit_flash > 0:
            col = (255, 255, 255)
        r = z.radius
        if z.kind == "boomer":
            r = int(z.radius + math.sin(z.wobble * 2) * 2)
        x, y = int(z.x), int(z.y)
        arm = darken(col, 0.6)
        for side in (-0.55, 0.55):
            a = z.facing + side
            sx, sy = z.x + math.cos(a) * r * 0.7, z.y + math.sin(a) * r * 0.7
            reach = r + 8 + math.sin(z.wobble + side * 4) * 4
            ex = z.x + math.cos(z.facing + side * 0.4) * reach
            ey = z.y + math.sin(z.facing + side * 0.4) * reach
            pygame.draw.line(surf, arm, (sx, sy), (ex, ey), max(3, r // 4))
        pygame.draw.circle(surf, darken(col, 0.45), (x, y), r + 3)
        pygame.draw.circle(surf, col, (x, y), r)
        if z.kind == "brute":
            pygame.draw.circle(surf, darken(col, 0.7), (x, y), r - 8, 3)
        if z.max_hp > 2 and z.hp < z.max_hp:
            w = r * 2
            pygame.draw.rect(surf, (40, 0, 0), (x - r, y - r - 12, w, 5))
            pygame.draw.rect(surf, (230, 60, 50),
                             (x - r, y - r - 12, int(w * z.hp / z.max_hp), 5))

    def draw_zombie_eyes(self, surf, z):
        frozen = self.frozen_timer > 0
        color = (210, 240, 255) if frozen else (255, 40, 30)
        for side in (-0.35, 0.35):
            a = z.facing + side
            ex = z.x + math.cos(a) * z.radius * 0.55
            ey = z.y + math.sin(a) * z.radius * 0.55
            pygame.draw.circle(surf, color, (int(ex), int(ey)),
                               max(2, z.radius // 6))

    def draw_world(self):
        w = self.world
        p = self.player
        w.blit(self.bg, (0, 0))
        for pk in self.pickups:
            if pk.life < 3 and int(pk.life * 8) % 2 == 0:
                continue
            color, label = PICKUP_STYLE[pk.kind]
            y = pk.y + math.sin(pk.bob) * 3
            pygame.draw.circle(w, darken(color, 0.4), (int(pk.x), int(y)), 15)
            pygame.draw.circle(w, color, (int(pk.x), int(y)), 12)
            draw_text(w, label, hud_font, 20, (255, 255, 255), shadow=False,
                      center=(int(pk.x), int(y)))
        if self.decoy:
            pulse = 10 + abs(math.sin(self.decoy_timer * 10)) * 8
            pygame.draw.circle(w, (120, 30, 10), self.decoy, int(pulse + 10))
            pygame.draw.circle(w, (255, 120, 40), self.decoy, int(pulse))
            pygame.draw.circle(w, (255, 240, 200), self.decoy, 5)
        for z in self.zombies:
            self.draw_zombie(w, z)
        for b in self.bullets:
            tail = (b.x - b.vx * 0.02, b.y - b.vy * 0.02)
            pygame.draw.line(w, (255, 230, 150), tail, (b.x, b.y), 3)
        if p.health > 0 or self.state == "playing":
            p.draw(w)
        for pt in self.particles:
            size = max(1, int(pt.size * pt.life / pt.max_life))
            pygame.draw.circle(w, pt.color, (int(pt.x), int(pt.y)), size)
        if self.frozen_timer > 0:
            self.overlay.fill((120, 180, 255, 45))
            w.blit(self.overlay, (0, 0))
        w.blit(self.vignette, (int(p.x - WIDTH), int(p.y - HEIGHT)))
        for z in self.zombies:
            self.draw_zombie_eyes(w, z)
        for t in self.texts:
            alpha_color = mix((0, 0, 0), t.color, clamp(t.life * 1.5, 0, 1))
            draw_text(w, t.text, hud_font, t.size, alpha_color,
                      center=(int(t.x), int(t.y)))

    def draw_rain(self):
        for x, y, s in self.rain:
            pygame.draw.line(screen, (85, 95, 115), (x - 4, y - 16), (x, y), 1)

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
        # Score
        draw_text(screen, f"{self.score:,}", hud_font, 36, (255, 255, 255),
                  topleft=(20, 16))
        draw_text(screen, f"BEST {max(self.highscore, self.score):,}", small_font, 16,
                  (170, 170, 180), topleft=(22, 58))
        # Wave + remaining
        left = len(self.zombies) + len(self.to_spawn)
        draw_text(screen, f"WAVE {self.wave}", hud_font, 30, (255, 255, 255),
                  center=(WIDTH // 2, 30))
        draw_text(screen, f"{left} infected left", small_font, 16, (200, 200, 200),
                  center=(WIDTH // 2, 58))
        # Threat stars (the "wanted level")
        level = self.threat_level()
        for i in range(5):
            cx = WIDTH - 30 - (4 - i) * 34
            pts = star_points(cx, 32, 14, 6)
            if i < level:
                flash = level == 5 and int(self.time_alive * 4) % 2 == 0
                pygame.draw.polygon(screen, (255, 255, 255) if flash else (255, 210, 60), pts)
            pygame.draw.polygon(screen, (30, 30, 30), pts, 2)
        # Multiplier
        if self.multiplier() > 1:
            draw_text(screen, f"x{self.multiplier()} COMBO", hud_font, 26,
                      (255, 200, 60), topright=(WIDTH - 20, 56))
        # Health
        bar = pygame.Rect(20, HEIGHT - 44, 260, 22)
        pygame.draw.rect(screen, (40, 10, 10), bar, border_radius=6)
        frac = clamp(p.health / p.max_health, 0, 1)
        hp_color = mix((220, 40, 40), (80, 220, 90), frac)
        pygame.draw.rect(screen, hp_color, (bar.x, bar.y, int(bar.width * frac), bar.height),
                         border_radius=6)
        pygame.draw.rect(screen, (0, 0, 0), bar, 2, border_radius=6)
        draw_text(screen, f"HP {int(p.health)}", small_font, 16, (255, 255, 255),
                  midleft=(bar.x + 8, bar.centery))
        # Ammo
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
        # Abilities
        x0 = WIDTH // 2 - 195
        self.draw_ability(x0, "SPACE", "DASH", p.dash_cooldown, DASH_COOLDOWN,
                          p.dash_timer > 0)
        self.draw_ability(x0 + 135, "F", "FREEZE", self.freeze_cd, FREEZE_COOLDOWN,
                          self.frozen_timer > 0)
        self.draw_ability(x0 + 270, "Q", "DECOY", self.decoy_cd, DECOY_COOLDOWN,
                          self.decoy is not None)
        # Wave banner
        if self.banner_timer > 0:
            fade = clamp(self.banner_timer, 0, 1)
            color = mix((0, 0, 0), (230, 50, 40), fade)
            draw_text(screen, f"WAVE {self.wave}", title_font, 110, color,
                      center=(WIDTH // 2, HEIGHT // 2 - 40))
            if self.wave == 2:
                tip = "Runners incoming. They are fast."
            elif self.wave == 3:
                tip = "Brutes have joined the horde. Aim for the big ones."
            elif self.wave == 4:
                tip = "Orange ones explode. Use that."
            else:
                tip = "Survive."
            draw_text(screen, tip, small_font, 20, mix((0, 0, 0), (230, 230, 230), fade),
                      center=(WIDTH // 2, HEIGHT // 2 + 30))
        # Crosshair
        mx, my = pygame.mouse.get_pos()
        c = (255, 255, 255)
        pygame.draw.circle(screen, c, (mx, my), 12, 2)
        for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            pygame.draw.line(screen, c, (mx + dx * 6, my + dy * 6),
                             (mx + dx * 18, my + dy * 18), 2)

    def draw_title(self):
        screen.blit(self.base_bg, (0, 0))
        screen.blit(self.vignette, (0, 0), area=pygame.Rect(WIDTH // 2, HEIGHT // 2, WIDTH, HEIGHT))
        self.draw_rain()
        draw_text(screen, "K'TAH", title_font, 150, (210, 40, 35),
                  center=(WIDTH // 2, 200))
        draw_text(screen, "D E A D   C I T Y", hud_font, 34, (230, 230, 230),
                  center=(WIDTH // 2, 300))
        lines = [
            "WASD  move          MOUSE  aim          CLICK  shoot",
            "SPACE  dash         R  reload           F  freeze horde",
            "Q  throw decoy flare at the mouse       P  pause",
        ]
        for i, line in enumerate(lines):
            draw_text(screen, line, small_font, 18, (190, 190, 200),
                      center=(WIDTH // 2, 410 + i * 30))
        pulse = int(160 + 95 * abs(math.sin(self.title_time * 3)))
        draw_text(screen, "PRESS ENTER", hud_font, 36, (pulse, pulse, pulse),
                  center=(WIDTH // 2, 560))
        if self.highscore:
            draw_text(screen, f"BEST SCORE  {self.highscore:,}", small_font, 18,
                      (255, 210, 60), center=(WIDTH // 2, 620))

    def draw_gameover(self):
        screen.blit(self.snapshot, (0, 0))
        self.overlay.fill((0, 0, 0, 120))
        screen.blit(self.overlay, (0, 0))
        self.draw_rain()
        draw_text(screen, "WASTED", title_font, 140, (200, 30, 30),
                  center=(WIDTH // 2, HEIGHT // 2 - 120))
        minutes, seconds = divmod(int(self.time_alive), 60)
        stats = [
            f"SCORE  {self.score:,}",
            f"WAVE  {self.wave}     KILLS  {self.kills}     TIME  {minutes}:{seconds:02d}",
        ]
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
        self.draw_world()
        ox = random.uniform(-self.shake, self.shake)
        oy = random.uniform(-self.shake, self.shake)
        screen.fill((0, 0, 0))
        screen.blit(self.world, (int(ox), int(oy)))
        self.draw_rain()
        if self.hurt_flash > 0:
            self.overlay.fill((200, 0, 0, int(160 * self.hurt_flash)))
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
