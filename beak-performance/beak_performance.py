"""Beak Performance: a tiny bird-dodging game written with Pygame.

Controls:
    UP arrow    flap upward
    DOWN arrow  dive downward
    SPACE       start / play again (from the title or game over screen)
    ESC         quit

Fly the bird (a circle) through the gaps between the pipes (rectangles).
Each pipe you pass is worth one point. When you hit a pipe, the ground or
the ceiling, the game over screen shows your score and a random quote from
a free public quotes API, and a line is appended to scores.txt.
"""

import json
import random
import threading
import urllib.request
from datetime import datetime
from pathlib import Path

import pygame

# ---------------------------------------------------------------- settings
WIDTH, HEIGHT = 480, 640
FPS = 60

BIRD_X = 120
BIRD_RADIUS = 16
GRAVITY = 0.45
FLAP_SPEED = -7.5
DIVE_SPEED = 7.0
MAX_FALL_SPEED = 10.0

PIPE_WIDTH = 70
PIPE_GAP = 170
PIPE_SPEED = 3.0
PIPE_SPACING = 220  # horizontal distance between pipe pairs
GROUND_HEIGHT = 60

SKY = (135, 206, 235)
GROUND = (222, 184, 135)
GRASS = (96, 170, 72)
PIPE_COLOR = (60, 160, 80)
PIPE_EDGE = (30, 100, 45)
BIRD_COLOR = (255, 200, 40)
BEAK_COLOR = (255, 120, 30)
WHITE = (255, 255, 255)
BLACK = (20, 20, 20)
PANEL = (0, 0, 0, 160)

SCORES_FILE = Path(__file__).with_name("scores.txt")

# Free, public quote APIs, tried in order. No API key needed for either.
QUOTE_SOURCES = [
    ("https://zenquotes.io/api/random",
     lambda data: (data[0]["q"], data[0]["a"])),
    ("https://dummyjson.com/quotes/random",
     lambda data: (data["quote"], data["author"])),
]
FALLBACK_QUOTE = ("The sky is not the limit, it's just the view.", "Unknown")


# ------------------------------------------------------------------ quotes
def fetch_quote():
    """Return (quote, author) from the first quotes API that answers."""
    for url, parse in QUOTE_SOURCES:
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": "beak-performance-game"})
            with urllib.request.urlopen(request, timeout=5) as response:
                data = json.loads(response.read().decode("utf-8"))
            quote, author = parse(data)
            if quote:
                return quote, author
        except Exception:
            continue  # try the next source
    return FALLBACK_QUOTE


def save_score(score):
    """Append one line with the current datetime and the score."""
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(SCORES_FILE, "a", encoding="utf-8") as f:
        f.write(f"{stamp} score={score}\n")


def best_score():
    """Read scores.txt and return the highest score recorded so far."""
    if not SCORES_FILE.exists():
        return 0
    best = 0
    for line in SCORES_FILE.read_text(encoding="utf-8").splitlines():
        if "score=" in line:
            try:
                best = max(best, int(line.split("score=")[1]))
            except ValueError:
                pass
    return best


def wrap_text(text, font, max_width):
    """Split text into lines that fit within max_width pixels."""
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if font.size(trial)[0] <= max_width:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


# ------------------------------------------------------------- game pieces
class Bird:
    def __init__(self):
        self.y = HEIGHT / 2
        self.speed = 0.0

    def flap(self):
        self.speed = FLAP_SPEED

    def dive(self):
        self.speed = max(self.speed, DIVE_SPEED)

    def update(self):
        self.speed = min(self.speed + GRAVITY, MAX_FALL_SPEED)
        self.y += self.speed

    def draw(self, screen):
        x, y = BIRD_X, int(self.y)
        pygame.draw.circle(screen, BIRD_COLOR, (x, y), BIRD_RADIUS)
        pygame.draw.circle(screen, BLACK, (x, y), BIRD_RADIUS, 2)
        # eye and beak so the circle reads as a bird
        pygame.draw.circle(screen, WHITE, (x + 6, y - 5), 5)
        pygame.draw.circle(screen, BLACK, (x + 7, y - 5), 2)
        pygame.draw.polygon(screen, BEAK_COLOR,
                            [(x + 13, y - 2), (x + 26, y + 3), (x + 13, y + 7)])
        # wing flips up while rising, down while falling
        wing_y = y - 6 if self.speed < 0 else y + 6
        pygame.draw.ellipse(screen, (230, 170, 30), (x - 14, wing_y - 4, 16, 9))


class PipePair:
    def __init__(self, x):
        self.x = float(x)
        top_min = 60
        top_max = HEIGHT - GROUND_HEIGHT - PIPE_GAP - 60
        self.gap_top = random.randint(top_min, top_max)
        self.passed = False

    def rects(self):
        top = pygame.Rect(int(self.x), 0, PIPE_WIDTH, self.gap_top)
        bottom_y = self.gap_top + PIPE_GAP
        bottom = pygame.Rect(int(self.x), bottom_y, PIPE_WIDTH,
                             HEIGHT - GROUND_HEIGHT - bottom_y)
        return top, bottom

    def update(self):
        self.x -= PIPE_SPEED

    def draw(self, screen):
        for rect in self.rects():
            pygame.draw.rect(screen, PIPE_COLOR, rect)
            pygame.draw.rect(screen, PIPE_EDGE, rect, 3)

    def hits(self, bird):
        """Circle-vs-rectangle collision test."""
        for rect in self.rects():
            nearest_x = max(rect.left, min(BIRD_X, rect.right))
            nearest_y = max(rect.top, min(bird.y, rect.bottom))
            dx, dy = BIRD_X - nearest_x, bird.y - nearest_y
            if dx * dx + dy * dy < BIRD_RADIUS * BIRD_RADIUS:
                return True
        return False


# -------------------------------------------------------------------- game
class Game:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("Beak Performance")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        self.big_font = pygame.font.SysFont("arial", 48, bold=True)
        self.font = pygame.font.SysFont("arial", 24, bold=True)
        self.small_font = pygame.font.SysFont("arial", 18)
        self.clouds = [[random.randint(0, WIDTH), random.randint(40, 250)]
                       for _ in range(5)]
        self.best = best_score()
        self.state = "title"  # title, playing, game_over
        self.reset()

    def reset(self):
        self.bird = Bird()
        self.pipes = [PipePair(WIDTH + 100 + i * PIPE_SPACING)
                      for i in range(3)]
        self.score = 0
        self.quote = None

    # -- state changes
    def start(self):
        self.reset()
        self.state = "playing"

    def crash(self):
        self.state = "game_over"
        save_score(self.score)
        self.best = max(self.best, self.score)
        # Fetch the quote in the background so the window never freezes.
        threading.Thread(target=self._load_quote, daemon=True).start()

    def _load_quote(self):
        self.quote = fetch_quote()

    # -- main loop
    def run(self):
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    running = self.handle_key(event.key)
            if self.state == "playing":
                self.update()
            self.draw()
            self.clock.tick(FPS)
        pygame.quit()

    def handle_key(self, key):
        if key == pygame.K_ESCAPE:
            return False
        if self.state == "playing":
            if key == pygame.K_UP:
                self.bird.flap()
            elif key == pygame.K_DOWN:
                self.bird.dive()
        elif key in (pygame.K_SPACE, pygame.K_UP, pygame.K_RETURN):
            # On the game over screen, wait for the quote before restarting
            # so a held-down UP arrow doesn't skip straight past it.
            if self.state == "title" or self.quote is not None:
                self.start()
        return True

    def update(self):
        self.bird.update()
        for pipe in self.pipes:
            pipe.update()
            if not pipe.passed and pipe.x + PIPE_WIDTH < BIRD_X:
                pipe.passed = True
                self.score += 1
        # recycle pipes that scrolled off the left edge
        if self.pipes[0].x + PIPE_WIDTH < 0:
            self.pipes.pop(0)
            self.pipes.append(PipePair(self.pipes[-1].x + PIPE_SPACING))
        for cloud in self.clouds:
            cloud[0] -= 0.5
            if cloud[0] < -80:
                cloud[0], cloud[1] = WIDTH + 40, random.randint(40, 250)

        hit_ground = self.bird.y + BIRD_RADIUS >= HEIGHT - GROUND_HEIGHT
        hit_ceiling = self.bird.y - BIRD_RADIUS <= 0
        if hit_ground or hit_ceiling or any(p.hits(self.bird) for p in self.pipes):
            self.crash()

    # -- drawing
    def draw_text(self, text, font, y, color=WHITE, shadow=True):
        surface = font.render(text, True, color)
        rect = surface.get_rect(center=(WIDTH // 2, y))
        if shadow:
            self.screen.blit(font.render(text, True, BLACK), rect.move(2, 2))
        self.screen.blit(surface, rect)

    def draw_background(self):
        self.screen.fill(SKY)
        for x, y in self.clouds:
            for dx, dy, r in ((0, 0, 20), (22, -8, 26), (46, 0, 20)):
                pygame.draw.circle(self.screen, WHITE, (int(x + dx), y + dy), r)

    def draw_ground(self):
        ground_top = HEIGHT - GROUND_HEIGHT
        pygame.draw.rect(self.screen, GROUND, (0, ground_top, WIDTH, GROUND_HEIGHT))
        pygame.draw.rect(self.screen, GRASS, (0, ground_top, WIDTH, 10))

    def draw_panel(self, top, height):
        panel = pygame.Surface((WIDTH - 40, height), pygame.SRCALPHA)
        panel.fill(PANEL)
        self.screen.blit(panel, (20, top))

    def draw(self):
        self.draw_background()
        for pipe in self.pipes:
            pipe.draw(self.screen)
        self.draw_ground()
        self.bird.draw(self.screen)

        if self.state == "title":
            self.draw_panel(150, 280)
            self.draw_text("Beak Performance", self.big_font, 200)
            self.draw_text("UP arrow: flap    DOWN arrow: dive", self.small_font, 270)
            self.draw_text("Fly through the gaps in the pipes!", self.small_font, 300)
            self.draw_text(f"Best score: {self.best}", self.font, 350)
            self.draw_text("Press SPACE to start", self.font, 400)
        elif self.state == "playing":
            self.draw_text(str(self.score), self.big_font, 60)
        else:
            self.draw_game_over()
        pygame.display.flip()

    def draw_game_over(self):
        self.draw_panel(90, 460)
        self.draw_text("Game Over", self.big_font, 140)
        self.draw_text(f"Score: {self.score}", self.font, 200)
        self.draw_text(f"Best: {self.best}", self.small_font, 235)
        if self.quote is None:
            self.draw_text("Fetching a quote...", self.small_font, 320)
        else:
            quote, author = self.quote
            y = 290
            for line in wrap_text(f"“{quote}”", self.small_font, WIDTH - 80)[:7]:
                self.draw_text(line, self.small_font, y)
                y += 26
            self.draw_text(f"— {author}", self.small_font, y + 8, (255, 230, 150))
            self.draw_text("SPACE to play again, ESC to quit", self.small_font, 520)


if __name__ == "__main__":
    Game().run()
