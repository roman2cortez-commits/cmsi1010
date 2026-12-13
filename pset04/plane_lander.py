"""A animation of a plane landing, controlled by the user.

The plane begins in a flying state. The user presses the down arrow key to
start descending. When the plane is close to the ground, the user must
press the up arrow key to raise the nose, otherwise the plane will crash.
After the plane touches the ground, the user presses the down arrow key
to lower the nose. Then they must press the return key to start braking.
The plane will come to a stop. At this point, the user can press the right
arrow key to start the plane again. It will accelerate on the ground until
it is going fast enough, at which point the user presses the up arrow key
to take off. The plane will then rise to a cruising altitude and fly until
the user presses the down arrow key to start descending again.

Enhancements added to the starter code:

1. Speedometer: the plane's speed is shown in the top-left corner.
2. Speed control: while in the air, hold W to speed up and S to slow down.
3. Score: each landing that comes to a full stop is worth +1 and each
   crash costs 1. After a crash, press R to start a new flight.
4. Fuel gauge: fuel burns while the plane is in the air, faster at higher
   speeds. If it runs out, the nose drops and the plane glides down, and
   it cannot climb again, so the user has to land it. The tank refills
   while the plane is stopped on the ground.
5. Clouds: puffy clouds drift across the sky more slowly than the trees
   pass, which gives the scene some depth.
6. Smooth rotation: the plane now tilts gradually toward its new angle
   instead of snapping to it.
7. On-screen instructions: a line at the top of the screen tells the
   user which key to press next.
8. Prettier trees: the trees have layered, shaded leaves.
"""

import math
import random
from dataclasses import dataclass
import pygame

WIDTH, HEIGHT = 1024, 600
SKY_COLOR = (135, 240, 255)
GRASS_COLOR = (128, 255, 100)
GRASS_HEIGHT = 100
GRASS_TOP = HEIGHT - GRASS_HEIGHT
GRASS_RECTANGLE = (0, GRASS_TOP, WIDTH, GRASS_HEIGHT)
GROUND_LEVEL = HEIGHT - (GRASS_HEIGHT // 2)
TREE_SPACING = 173
MAX_PLANE_SPEED = 23
TOP_AIR_SPEED = 40
MIN_AIR_SPEED = 5
SPEED_CHANGE_PER_FRAME = 0.2
AIR_STATES = ("flying", "descending", "landing", "rising")
CRUISING_ALTITUDE = 50
ROTATION_SMOOTHING = 0.1
MAX_FUEL = 100
FUEL_BURN_PER_SPEED = 0.0025
REFUEL_PER_FRAME = 0.5
CLOUD_PARALLAX = 0.3
TEXT_COLOR = (0, 0, 0)

INSTRUCTIONS = {
    "flying": "DOWN: start descending    W / S: speed up / slow down",
    "descending": "UP: raise the nose when you are close to the ground",
    "landing": "Touching down...",
    "touching": "DOWN: lower the nose",
    "down": "RETURN: brake",
    "braking": "Braking...",
    "stopped": "RIGHT: start rolling for takeoff",
    "starting": "UP: take off once you reach full speed",
    "rising": "Climbing to cruising altitude...",
    "crashed": "You crashed!  R: try again",
}

pygame.init()
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Plane Landing")
clock = pygame.time.Clock()
SPEED_FONT = pygame.font.SysFont(None, 36)
SMALL_FONT = pygame.font.SysFont(None, 28)


@dataclass
class Plane:
    x: int
    y: int
    state: str = "flying"
    speed: int = MAX_PLANE_SPEED
    rotation: float = 0
    target_rotation: float = 0
    fuel: float = MAX_FUEL
    color: tuple = (100, 100, 100)

    def draw(self):
        base_coords = [
            (-16, 0), (-13, 2), (-15, 7), (-12, 7), (-8, 2), (-1, 2),
            (-6, 6), (-5, 6), (8, 2), (16, 2), (19, -2), (8, -2),
            (-5, -8), (-6, -8), (-1, -2), (-13, -2)]
        rotated = [
            (x * math.cos(self.rotation) - y * math.sin(self.rotation),
             x * math.sin(self.rotation) + y * math.cos(self.rotation))
            for x, y in base_coords]
        coords = [(WIDTH//2 + 4*x, self.y - 4*y) for x, y in rotated]
        pygame.draw.polygon(screen, self.color, coords)

    # The states are:
    #
    # "flying"     : the plane is in the air at the cruising altitude,
    #                moving forward. The user can press the down arrow
    #                key to start descending.
    # "descending" : the plane is descending towards the ground, facing
    #                downwards. The user can press the up arrow key to
    #                raise the nose and start landing. If they raise the
    #                nose too early, the plane will start rising again.
    #                If they raise the nose too late, the plane will
    #                crash. Raising it just right will put the plane
    #                in the "landing" state.
    # "landing"    : the plane has just brought the nose up, right above
    #                the ground, and is still going down. When it hits
    #                the ground, it will be in the "touching" state.
    # "touching"   : the plane has just touched the ground, and is
    #                still moving forward with the nose up. The user
    #                can press the down arrow key to lower the nose,
    #                but it will still be moving forward fast.
    # "down"       : the user has just lowered the nose so all wheels
    #                are on the ground and the plane is moving
    #                forward. The user needs to press the Return key
    #                here to start braking.
    # "braking"    : the plane is on the ground, decelerating. When
    #                it comes to a stop, it will be in the "stopped"
    #                state.
    # "stopped"    : the plane has come to a stop on the ground.
    #                In the stopped state, the user can press the right
    #                arrow key to start the plane moving again.
    # "starting"   : the plane is starting to move on the ground, and
    #                the user can press the up arrow key to take off.
    # "rising"     : the plane is rising after touching down. It will
    #                keep rising until it reaches the cruising altitude
    #                in which case it will automatically level off and
    #                return to the "flying" state.
    # "crashed"    : the plane has crashed and is no longer moving.

    def move(self):
        global score
        # Ease the nose toward where it should point
        self.rotation += (self.target_rotation - self.rotation) \
            * ROTATION_SMOOTHING
        if self.state != "stopped":
            self.x += self.speed
        if self.state in AIR_STATES:
            self.burn_fuel()
        if self.state == "flying":
            pass
        elif self.state == "descending":
            self.y += self.speed * 0.1
            if self.y >= GROUND_LEVEL:
                self.state = "crashed"
                self.color = (255, 0, 0)  # red for crashed
                self.speed = 0
                self.y = GROUND_LEVEL
                score -= 1
        elif self.state == "landing":
            self.y += self.speed * 0.1
            if self.y >= GROUND_LEVEL:
                self.state = "touching"
                self.y = GROUND_LEVEL
        elif self.state == "touching":
            pass
        elif self.state == "down":
            pass
        elif self.state == "braking":
            self.speed -= 0.1
            if self.speed <= 0:
                self.speed = 0
                self.state = "stopped"
                score += 1
        elif self.state == "stopped":
            self.fuel = min(self.fuel + REFUEL_PER_FRAME, MAX_FUEL)
        elif self.state == "starting":
            self.y = GROUND_LEVEL
            self.speed += 0.1
            if self.speed >= MAX_PLANE_SPEED:
                self.speed = MAX_PLANE_SPEED
        elif self.state == "rising":
            self.y -= self.speed * 0.1
            if self.y <= CRUISING_ALTITUDE:
                self.y = CRUISING_ALTITUDE
                self.state = "flying"
                self.target_rotation = 0

    def burn_fuel(self):
        """Use up fuel; with an empty tank the plane can only glide down."""
        self.fuel = max(self.fuel - self.speed * FUEL_BURN_PER_SPEED, 0)
        if self.fuel == 0 and self.state in ("flying", "rising"):
            self.state = "descending"
            self.target_rotation = -0.2


def new_plane():
    return Plane(0, y=CRUISING_ALTITUDE)


plane = new_plane()
score = 0
clouds = [(random.randint(0, WIDTH), random.randint(40, 250),
           random.uniform(0.7, 1.3)) for _ in range(6)]


def draw_tree(x, y):
    pygame.draw.rect(screen, (110, 60, 20), (x-6, y-25, 12, 25))
    for i, shade in enumerate([(0, 100, 0), (0, 128, 0), (40, 160, 40)]):
        bottom = y - 20 - i * 25
        width = 34 - i * 7
        pygame.draw.polygon(screen, shade, [
            (x - width, bottom), (x + width, bottom), (x, bottom - 50)])


def draw_cloud(x, y, size):
    for dx, dy, r in [(0, 0, 22), (25, -10, 28), (52, 0, 22), (26, 8, 22)]:
        pygame.draw.circle(screen, (255, 255, 255),
                           (int(x + dx * size), int(y + dy * size)),
                           int(r * size))


def draw_clouds():
    # Clouds move slower than the trees, and wrap around the screen
    span = WIDTH + 200
    for x, y, size in clouds:
        screen_x = (x - plane.x * CLOUD_PARALLAX) % span - 100
        draw_cloud(screen_x, y, size)


def draw_speedometer(speed):
    """Show the plane's current speed as a number in the top-left corner."""
    text = SPEED_FONT.render(f"Speed: {speed:.0f}", True, TEXT_COLOR)
    screen.blit(text, (20, 20))


def draw_fuel_gauge(fuel):
    """Show a bar that turns red when the tank is nearly empty."""
    label = SMALL_FONT.render("Fuel", True, TEXT_COLOR)
    screen.blit(label, (20, 60))
    pygame.draw.rect(screen, TEXT_COLOR, (75, 60, 152, 20), 2)
    color = (220, 30, 30) if fuel < 25 else (30, 160, 30)
    pygame.draw.rect(screen, color, (77, 62, int(148 * fuel / MAX_FUEL), 16))


def draw_score():
    text = SPEED_FONT.render(f"Score: {score}", True, TEXT_COLOR)
    screen.blit(text, (WIDTH - text.get_width() - 20, 20))


def draw_instructions():
    text = SMALL_FONT.render(INSTRUCTIONS[plane.state], True, TEXT_COLOR)
    screen.blit(text, ((WIDTH - text.get_width()) // 2, 25))


def draw_scene():
    screen.fill(SKY_COLOR)
    draw_clouds()
    pygame.draw.rect(screen, GRASS_COLOR, GRASS_RECTANGLE)
    x = -(plane.x % TREE_SPACING)
    while x < WIDTH + TREE_SPACING:
        draw_tree(x, GRASS_TOP)
        x += TREE_SPACING
    plane.draw()
    plane.move()
    draw_speedometer(plane.speed)
    draw_fuel_gauge(plane.fuel)
    draw_score()
    draw_instructions()
    clock.tick(60)
    pygame.display.flip()


while True:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            pygame.display.quit()
            raise SystemExit
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_DOWN and plane.state == "flying":
                plane.target_rotation = -0.2
                plane.state = "descending"
            elif event.key == pygame.K_UP and plane.state == "descending":
                if plane.y >= GROUND_LEVEL - 100:
                    plane.target_rotation = 0.2
                    plane.state = "landing"
                elif plane.fuel > 0:
                    # Too early, so the plane climbs back up
                    plane.target_rotation = 0.2
                    plane.state = "rising"
            elif event.key == pygame.K_DOWN and plane.state == "touching":
                plane.target_rotation = 0
                plane.state = "down"
            elif event.key == pygame.K_RETURN and plane.state == "down":
                plane.state = "braking"
            elif event.key == pygame.K_RIGHT and plane.state == "stopped":
                plane.state = "starting"
            elif event.key == pygame.K_UP and plane.state == "starting" \
                    and plane.speed == MAX_PLANE_SPEED:
                plane.target_rotation = 0.1
                plane.state = "rising"
            elif event.key == pygame.K_r and plane.state == "crashed":
                plane = new_plane()
    keys = pygame.key.get_pressed()
    if plane.state in AIR_STATES:
        if keys[pygame.K_w]:
            plane.speed = min(plane.speed + SPEED_CHANGE_PER_FRAME,
                              TOP_AIR_SPEED)
        if keys[pygame.K_s]:
            plane.speed = max(plane.speed - SPEED_CHANGE_PER_FRAME,
                              MIN_AIR_SPEED)
    draw_scene()
