"""
CORNERED — a Red vs Blue pursuit simulation built with Pygame.

80 Red agents (the "good guys") try to survive.
20 Blue agents (the attackers) hunt them down, herding them into corners
and walls. On contact, a Red agent shatters into particles and slowly
fades out of existence.

Controls:
    R      - restart the simulation
    SPACE  - pause / resume
    ESC    - quit
"""

import pygame
import random
import math
import sys
from collections import deque

# --------------------------------------------------------------------------
# Setup
# --------------------------------------------------------------------------
pygame.init()

WIDTH, HEIGHT = 1000, 560
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("CORNERED — Red vs Blue Simulation")
clock = pygame.time.Clock()
FPS = 60

FONT_BIG = pygame.font.SysFont("consolas", 30, bold=True)
FONT_MED = pygame.font.SysFont("consolas", 15, bold=True)
FONT_SMALL = pygame.font.SysFont("consolas", 11)

NUM_RED = 80
NUM_BLUE = 20

RED_CORE = (255, 90, 90)
RED_GLOW = (255, 60, 60)
BLUE_CORE = (100, 190, 255)
BLUE_GLOW = (60, 140, 255)
WHITE = (235, 240, 250)
PANEL_BG = (10, 12, 22)

# --------------------------------------------------------------------------
# Pre-rendered background (radial vignette + subtle grid)
# --------------------------------------------------------------------------
def build_background():
    bg = pygame.Surface((WIDTH, HEIGHT))
    top = pygame.Color(10, 12, 24)
    bottom = pygame.Color(20, 10, 30)
    for y in range(HEIGHT):
        t = y / HEIGHT
        c = top.lerp(bottom, t)
        pygame.draw.line(bg, c, (0, y), (WIDTH, y))

    # faint grid
    grid = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    step = 60
    for x in range(0, WIDTH, step):
        pygame.draw.line(grid, (255, 255, 255, 10), (x, 0), (x, HEIGHT))
    for y in range(0, HEIGHT, step):
        pygame.draw.line(grid, (255, 255, 255, 10), (0, y), (WIDTH, y))
    bg.blit(grid, (0, 0))

    # vignette
    vignette = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    max_r = math.hypot(WIDTH / 2, HEIGHT / 2)
    cx, cy = WIDTH / 2, HEIGHT / 2
    steps = 40
    for i in range(steps, 0, -1):
        r = max_r * i / steps
        alpha = int(70 * (i / steps) ** 2)
        pygame.draw.circle(vignette, (0, 0, 0, alpha), (int(cx), int(cy)), int(r))
    bg.blit(vignette, (0, 0), special_flags=pygame.BLEND_RGBA_SUB)
    return bg


BACKGROUND = build_background()


# --------------------------------------------------------------------------
# Drifting background particles (atmosphere, not part of the sim)
# --------------------------------------------------------------------------
class Dust:
    def __init__(self):
        self.pos = pygame.Vector2(random.uniform(0, WIDTH), random.uniform(0, HEIGHT))
        self.vel = pygame.Vector2(random.uniform(-0.15, 0.15), random.uniform(-0.15, 0.15))
        self.r = random.uniform(0.6, 1.8)
        self.a = random.randint(20, 70)

    def update(self):
        self.pos += self.vel
        self.pos.x %= WIDTH
        self.pos.y %= HEIGHT

    def draw(self, surf):
        pygame.draw.circle(surf, (255, 255, 255, self.a), self.pos, self.r)


DUST = [Dust() for _ in range(120)]


# --------------------------------------------------------------------------
# Hit particles (the burst when a Red agent is caught)
# --------------------------------------------------------------------------
class Spark:
    __slots__ = ("pos", "vel", "life", "max_life", "color", "r")

    def __init__(self, pos, color):
        angle = random.uniform(0, math.tau)
        speed = random.uniform(1.5, 5.0)
        self.pos = pygame.Vector2(pos)
        self.vel = pygame.Vector2(math.cos(angle), math.sin(angle)) * speed
        self.max_life = random.uniform(25, 50)
        self.life = self.max_life
        self.color = color
        self.r = random.uniform(1.5, 3.5)

    def update(self):
        self.pos += self.vel
        self.vel *= 0.94
        self.life -= 1

    def draw(self, surf):
        if self.life <= 0:
            return
        t = self.life / self.max_life
        alpha = max(0, int(255 * t))
        r = max(0.5, self.r * t)
        s = pygame.Surface((int(r * 4) + 2, int(r * 4) + 2), pygame.SRCALPHA)
        c = (*self.color, alpha)
        pygame.draw.circle(s, c, s.get_rect().center, r)
        surf.blit(s, (self.pos.x - s.get_width() / 2, self.pos.y - s.get_height() / 2),
                   special_flags=pygame.BLEND_RGBA_ADD)


SPARKS = []


# --------------------------------------------------------------------------
# Helper: steering
# --------------------------------------------------------------------------
def limit(v, max_len):
    if v.length_squared() > max_len * max_len and v.length_squared() > 0:
        v.scale_to_length(max_len)
    return v


def wrap_angle_vec(vel):
    if vel.length_squared() == 0:
        return 0.0
    return math.atan2(vel.y, vel.x)


# --------------------------------------------------------------------------
# Agent
# --------------------------------------------------------------------------
class Agent:
    def __init__(self, x, y, team):
        self.pos = pygame.Vector2(x, y)
        ang = random.uniform(0, math.tau)
        self.vel = pygame.Vector2(math.cos(ang), math.sin(ang)) * random.uniform(1.0, 2.0)
        self.team = team  # "red" or "blue"

        if team == "red":
            self.max_speed = random.uniform(2.0, 2.4)
            self.max_force = 0.15
            self.radius = 4.0
            self.core = RED_CORE
            self.glow = RED_GLOW
        else:
            self.max_speed = random.uniform(2.3, 2.7)
            self.max_force = 0.20
            self.radius = 4.6
            self.core = BLUE_CORE
            self.glow = BLUE_GLOW

        self.alive = True
        self.dying = False
        self.alpha = 255.0
        self.scale = 1.0
        self.spin = 0.0
        self.trail = deque(maxlen=10)
        self.target = None
        self.wander_angle = random.uniform(0, math.tau)

    # -- steering behaviors ------------------------------------------------
    def seek(self, target_pos):
        desired = target_pos - self.pos
        if desired.length_squared() == 0:
            return pygame.Vector2(0, 0)
        desired = desired.normalize() * self.max_speed
        steer = desired - self.vel
        return limit(steer, self.max_force)

    def flee(self, threat_pos, radius):
        offset = self.pos - threat_pos
        dist = offset.length()
        if dist == 0 or dist > radius:
            return pygame.Vector2(0, 0)
        strength = (1 - dist / radius) ** 2
        desired = offset.normalize() * self.max_speed
        steer = desired - self.vel
        return limit(steer, self.max_force) * strength * 2.2

    def wander(self):
        self.wander_angle += random.uniform(-0.35, 0.35)
        force = pygame.Vector2(math.cos(self.wander_angle), math.sin(self.wander_angle))
        return force * self.max_force * 0.35

    def wall_avoid(self, margin=45):
        steer = pygame.Vector2(0, 0)
        if self.pos.x < margin:
            steer.x += (margin - self.pos.x) / margin
        elif self.pos.x > WIDTH - margin:
            steer.x -= (self.pos.x - (WIDTH - margin)) / margin
        if self.pos.y < margin:
            steer.y += (margin - self.pos.y) / margin
        elif self.pos.y > HEIGHT - margin:
            steer.y -= (self.pos.y - (HEIGHT - margin)) / margin
        if steer.length_squared() > 0:
            steer = steer.normalize() * self.max_speed - self.vel
            steer = limit(steer, self.max_force)
        return steer * 1.6

    def separate(self, others, radius):
        steer = pygame.Vector2(0, 0)
        count = 0
        for o in others:
            if o is self:
                continue
            d = self.pos.distance_to(o.pos)
            if 0 < d < radius:
                diff = (self.pos - o.pos) / d
                steer += diff
                count += 1
        if count > 0:
            steer /= count
        if steer.length_squared() > 0:
            steer = steer.normalize() * self.max_speed - self.vel
            steer = limit(steer, self.max_force)
        return steer

    def align_cohere(self, others, radius):
        avg_vel = pygame.Vector2(0, 0)
        avg_pos = pygame.Vector2(0, 0)
        count = 0
        for o in others:
            if o is self:
                continue
            d = self.pos.distance_to(o.pos)
            if 0 < d < radius:
                avg_vel += o.vel
                avg_pos += o.pos
                count += 1
        align = pygame.Vector2(0, 0)
        cohere = pygame.Vector2(0, 0)
        if count > 0:
            avg_vel /= count
            align = avg_vel - self.vel
            align = limit(align, self.max_force)

            avg_pos /= count
            cohere = self.seek(avg_pos)
        return align, cohere

    # -- lifecycle -----------------------------------------------------
    def apply(self, force, weight=1.0):
        self.vel += force * weight

    def move(self):
        self.vel = limit(self.vel, self.max_speed)
        self.pos += self.vel
        self.pos.x = max(4, min(WIDTH - 4, self.pos.x))
        self.pos.y = max(4, min(HEIGHT - 4, self.pos.y))
        self.trail.append(pygame.Vector2(self.pos))

    def start_dying(self):
        self.dying = True
        self.vel *= 0.3
        for _ in range(18):
            SPARKS.append(Spark(self.pos, self.core if random.random() > 0.4 else WHITE))

    def update_dying(self):
        self.alpha -= 6.5
        self.scale = max(0.0, self.scale - 0.028)
        self.spin += 0.25
        self.pos += self.vel
        self.vel *= 0.95
        if self.alpha <= 0:
            self.alive = False

    # -- drawing ---------------------------------------------------------
    def draw_trail(self, surf):
        n = len(self.trail)
        if n < 2:
            return
        for i in range(1, n):
            a = int(90 * (i / n)) if not self.dying else int(60 * (i / n) * max(0, self.alpha / 255))
            if a <= 0:
                continue
            p1 = self.trail[i - 1]
            p2 = self.trail[i]
            pygame.draw.line(surf, (*self.glow, a), p1, p2, 2)

    def draw(self, surf):
        if not self.alive:
            return
        angle = wrap_angle_vec(self.vel) + (self.spin if self.dying else 0.0)
        size = self.radius * (2.4 if not self.dying else 2.4 * self.scale)
        if size <= 0.2:
            return

        # triangle points (nose forward)
        p0 = pygame.Vector2(size, 0).rotate_rad(angle)
        p1 = pygame.Vector2(-size * 0.7, size * 0.62).rotate_rad(angle)
        p2 = pygame.Vector2(-size * 0.7, -size * 0.62).rotate_rad(angle)
        pts = [self.pos + p0, self.pos + p1, self.pos + p2]

        alpha = 255 if not self.dying else max(0, int(self.alpha))
        pad = int(size * 3) + 4
        glow_surf = pygame.Surface((pad * 2, pad * 2), pygame.SRCALPHA)
        center = pygame.Vector2(pad, pad)
        local_pts = [center + (p - self.pos) for p in pts]

        # outer glow (soft, additive)
        for k in range(3, 0, -1):
            glow_alpha = int(alpha * 0.14 * (4 - k))
            scaled = []
            for lp in local_pts:
                v = lp - center
                scaled.append(center + v * (1 + k * 0.35))
            pygame.draw.polygon(glow_surf, (*self.glow, glow_alpha), scaled)

        # core triangle
        pygame.draw.polygon(glow_surf, (*self.core, alpha), local_pts)
        pygame.draw.polygon(glow_surf, (*WHITE, min(alpha, 180)), local_pts, 1)

        surf.blit(glow_surf, (self.pos.x - pad, self.pos.y - pad), special_flags=pygame.BLEND_RGBA_ADD)


# --------------------------------------------------------------------------
# Simulation state
# --------------------------------------------------------------------------
class Simulation:
    def __init__(self):
        self.reds = []
        self.blues = []
        self.start_time = pygame.time.get_ticks()
        self.game_over = False
        self.paused = False
        self.trail_surface = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)

        # Reds start at the top, arranged in a flying-V formation with the
        # apex pointing down toward the blue team below.
        apex = pygame.Vector2(WIDTH * 0.5, HEIGHT * 0.42)
        row_spacing = 10.5
        half_angle = math.radians(34)
        for i in range(NUM_RED):
            row = i // 2 + 1
            side = 1 if i % 2 == 0 else -1
            x = apex.x + side * row * row_spacing * math.tan(half_angle) + random.uniform(-3, 3)
            y = apex.y - row * row_spacing + random.uniform(-3, 3)
            x = max(10, min(WIDTH - 10, x))
            y = max(10, min(HEIGHT * 0.52, y))
            self.reds.append(Agent(x, y, "red"))

        # Blues start scattered along the bottom, ready to close in.
        for _ in range(NUM_BLUE):
            x = random.uniform(20, WIDTH - 20)
            y = random.uniform(HEIGHT * 0.72, HEIGHT - 15)
            self.blues.append(Agent(x, y, "blue"))

        SPARKS.clear()

    # ---------------------------------------------------------------
    def update(self):
        if self.paused:
            return

        alive_reds = [r for r in self.reds if r.alive and not r.dying]

        # ---- Blue: hunt & herd ----
        for b in self.blues:
            if alive_reds:
                target = min(alive_reds, key=lambda r: r.pos.distance_squared_to(b.pos))
                predicted = target.pos + target.vel * 12
                seek_f = b.seek(predicted)
                b.apply(seek_f, 1.4)
            sep_f = b.separate(self.blues, 34)
            wall_f = b.wall_avoid(32)
            b.apply(sep_f, 1.1)
            b.apply(wall_f, 1.0)
            b.move()

        # ---- Red: flee, flock, wander ----
        for r in alive_reds:
            flee_total = pygame.Vector2(0, 0)
            for b in self.blues:
                flee_total += r.flee(b.pos, 120)
            sep_f = r.separate(alive_reds, 16)
            align_f, cohere_f = r.align_cohere(alive_reds, 44)
            wall_f = r.wall_avoid(50)
            wander_f = r.wander()

            r.apply(flee_total, 1.6)
            r.apply(sep_f, 1.2)
            r.apply(align_f, 0.5)
            r.apply(cohere_f, 0.25)
            r.apply(wall_f, 1.8)
            r.apply(wander_f, 0.6)
            r.move()

        # ---- Dying reds ----
        for r in self.reds:
            if r.dying:
                r.update_dying()

        # ---- Collisions ----
        for r in alive_reds:
            for b in self.blues:
                if r.pos.distance_to(b.pos) < (r.radius + b.radius) * 1.1:
                    r.start_dying()
                    break

        # ---- Sparks ----
        for s in SPARKS:
            s.update()
        SPARKS[:] = [s for s in SPARKS if s.life > 0]

        # ---- Dust ----
        for d in DUST:
            d.update()

        if not any(r.alive for r in self.reds):
            self.game_over = True

    # ---------------------------------------------------------------
    def draw(self):
        screen.blit(BACKGROUND, (0, 0))

        dust_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for d in DUST:
            d.draw(dust_surf)
        screen.blit(dust_surf, (0, 0))

        # fade trail surface
        fade = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        fade.fill((8, 10, 20, 40))
        self.trail_surface.blit(fade, (0, 0), special_flags=pygame.BLEND_RGBA_SUB)

        for r in self.reds:
            if r.alive:
                r.draw_trail(self.trail_surface)
        for b in self.blues:
            b.draw_trail(self.trail_surface)

        screen.blit(self.trail_surface, (0, 0))

        spark_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for s in SPARKS:
            s.draw(spark_surf)
        screen.blit(spark_surf, (0, 0))

        for r in self.reds:
            r.draw(screen)
        for b in self.blues:
            b.draw(screen)

        self.draw_hud()

        if self.game_over:
            self.draw_game_over()

    # ---------------------------------------------------------------
    def draw_hud(self):
        alive = sum(1 for r in self.reds if r.alive)
        elapsed = (pygame.time.get_ticks() - self.start_time) / 1000.0

        panel = pygame.Surface((210, 70), pygame.SRCALPHA)
        pygame.draw.rect(panel, (*PANEL_BG, 170), panel.get_rect(), border_radius=10)
        pygame.draw.rect(panel, (255, 255, 255, 40), panel.get_rect(), width=1, border_radius=10)
        screen.blit(panel, (12, 12))

        title = FONT_MED.render("CORNERED", True, WHITE)
        screen.blit(title, (22, 18))

        red_txt = FONT_SMALL.render(f"● Red survivors : {alive} / {NUM_RED}", True, RED_CORE)
        blue_txt = FONT_SMALL.render(f"● Blue hunters  : {NUM_BLUE}", True, BLUE_CORE)
        time_txt = FONT_SMALL.render(f"Time survived   : {elapsed:5.1f}s", True, WHITE)
        screen.blit(red_txt, (22, 38))
        screen.blit(blue_txt, (22, 53))
        screen.blit(time_txt, (22, 68))

        # bottom help bar
        help_txt = FONT_SMALL.render("SPACE pause   R restart   ESC quit", True, (200, 200, 210))
        screen.blit(help_txt, (WIDTH - help_txt.get_width() - 14, HEIGHT - 20))

    def draw_game_over(self):
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((5, 5, 10, 150))
        screen.blit(overlay, (0, 0))

        elapsed = (pygame.time.get_ticks() - self.start_time) / 1000.0
        msg = FONT_BIG.render("ALL RED AGENTS ELIMINATED", True, RED_CORE)
        sub = FONT_MED.render(f"Survived for {elapsed:.1f} seconds — press R to restart", True, WHITE)
        screen.blit(msg, msg.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 20)))
        screen.blit(sub, sub.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 34)))


# --------------------------------------------------------------------------
# Main loop
# --------------------------------------------------------------------------
def main():
    sim = Simulation()
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_r:
                    sim = Simulation()
                elif event.key == pygame.K_SPACE:
                    sim.paused = not sim.paused

        sim.update()
        sim.draw()

        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()