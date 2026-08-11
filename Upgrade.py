"""
CORNERED v2 — a Red vs Blue pursuit simulation built with Pygame.

80 Red agents (the "good guys") try to survive.
20 Blue agents (the attackers) hunt them down using coordinated flanking,
herding them into corners and walls. On contact, a Red agent shatters
into particles and slowly fades out of existence.

New in v2:
    - Camera shake + subtle tension-zoom + kill ripples/flashes
    - Longer tapered trails, speed-blur streaks, danger-pulsing auras
    - Blues flank & split targets instead of dog-piling one victim
    - Reds panic-scatter under threat and regroup when safe
    - Cornered reds can trigger a desperate "last stand" dash
    - Kill-streak combo text, slow-motion final kill, restart countdown,
      in-session survival-time leaderboard
    - Animated nebula background, pulsing energy-field boundary, scanlines

Controls:
    R      - restart the simulation (with countdown)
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
pygame.display.set_caption("CORNERED v2 — Red vs Blue Simulation")
clock = pygame.time.Clock()
FPS = 60

FONT_HUGE = pygame.font.SysFont("consolas", 54, bold=True)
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
GOLD = (255, 205, 90)

LEADERBOARD = []  # persists across in-process restarts


# --------------------------------------------------------------------------
# Soft glow sprite cache (used for nebula blobs, ripples, auras)
# --------------------------------------------------------------------------
_GLOW_CACHE = {}


def soft_circle(radius, color, max_alpha=160):
    key = (radius, color, max_alpha)
    if key in _GLOW_CACHE:
        return _GLOW_CACHE[key]
    size = radius * 2
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    steps = 18
    for i in range(steps, 0, -1):
        r = radius * i / steps
        a = int(max_alpha * (1 - i / steps) ** 1.6)
        pygame.draw.circle(surf, (*color, a), (radius, radius), int(r))
    _GLOW_CACHE[key] = surf
    return surf


# --------------------------------------------------------------------------
# Background: static base (grid + scanlines), animated nebula on top
# --------------------------------------------------------------------------
def build_static_background():
    bg = pygame.Surface((WIDTH, HEIGHT))
    top = pygame.Color(8, 8, 18)
    bottom = pygame.Color(16, 8, 24)
    for y in range(HEIGHT):
        t = y / HEIGHT
        c = top.lerp(bottom, t)
        pygame.draw.line(bg, c, (0, y), (WIDTH, y))

    grid = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    step = 40
    for x in range(0, WIDTH, step):
        pygame.draw.line(grid, (255, 255, 255, 8), (x, 0), (x, HEIGHT))
    for y in range(0, HEIGHT, step):
        pygame.draw.line(grid, (255, 255, 255, 8), (0, y), (WIDTH, y))
    bg.blit(grid, (0, 0))
    return bg


def build_scanlines():
    s = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    for y in range(0, HEIGHT, 3):
        pygame.draw.line(s, (0, 0, 0, 28), (0, y), (WIDTH, y))
    return s


BACKGROUND = build_static_background()
SCANLINES = build_scanlines()

NEBULA_COLORS = [(120, 30, 90), (30, 60, 140), (90, 20, 60), (20, 90, 130), (70, 20, 110)]


class NebulaBlob:
    def __init__(self):
        self.pos = pygame.Vector2(random.uniform(0, WIDTH), random.uniform(0, HEIGHT))
        self.vel = pygame.Vector2(random.uniform(-0.12, 0.12), random.uniform(-0.08, 0.08))
        self.radius = random.randint(160, 320)
        self.color = random.choice(NEBULA_COLORS)
        self.sprite = soft_circle(self.radius, self.color, max_alpha=34)
        self.phase = random.uniform(0, math.tau)

    def update(self, t):
        self.pos += self.vel
        if self.pos.x < -self.radius:
            self.pos.x = WIDTH + self.radius
        if self.pos.x > WIDTH + self.radius:
            self.pos.x = -self.radius
        if self.pos.y < -self.radius:
            self.pos.y = HEIGHT + self.radius
        if self.pos.y > HEIGHT + self.radius:
            self.pos.y = -self.radius

    def draw(self, surf, t):
        pulse = 0.85 + 0.15 * math.sin(t * 0.6 + self.phase)
        w = int(self.sprite.get_width() * pulse)
        h = int(self.sprite.get_height() * pulse)
        if w < 2 or h < 2:
            return
        scaled = pygame.transform.smoothscale(self.sprite, (w, h))
        surf.blit(scaled, (self.pos.x - w / 2, self.pos.y - h / 2), special_flags=pygame.BLEND_RGBA_ADD)


NEBULAS = [NebulaBlob() for _ in range(6)]


class Dust:
    def __init__(self):
        self.pos = pygame.Vector2(random.uniform(0, WIDTH), random.uniform(0, HEIGHT))
        self.vel = pygame.Vector2(random.uniform(-0.15, 0.15), random.uniform(-0.15, 0.15))
        self.r = random.uniform(0.5, 1.5)
        self.a = random.randint(20, 65)

    def update(self):
        self.pos += self.vel
        self.pos.x %= WIDTH
        self.pos.y %= HEIGHT

    def draw(self, surf):
        pygame.draw.circle(surf, (255, 255, 255, self.a), self.pos, self.r)


DUST = [Dust() for _ in range(90)]


def draw_boundary_field(surf, t):
    """Pulsing energy-field border that reinforces the 'no escape' feel."""
    margin = 10
    pulse = 0.5 + 0.5 * math.sin(t * 2.2)
    alpha = int(60 + 60 * pulse)
    rect = pygame.Rect(margin, margin, WIDTH - margin * 2, HEIGHT - margin * 2)
    color = (140, 90, 220, alpha)
    field = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    pygame.draw.rect(field, color, rect, width=2, border_radius=18)
    pygame.draw.rect(field, (color[0], color[1], color[2], alpha // 3), rect.inflate(10, 10), width=6, border_radius=22)
    surf.blit(field, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)


# --------------------------------------------------------------------------
# Particles: sparks (kill burst) & ripples (impact rings)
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
        self.r = random.uniform(1.3, 3.2)

    def update(self, dt_scale=1.0):
        self.pos += self.vel * dt_scale
        self.vel *= 0.94
        self.life -= dt_scale

    def draw(self, surf):
        if self.life <= 0:
            return
        t = self.life / self.max_life
        alpha = max(0, int(255 * t))
        r = max(0.5, self.r * t)
        s = pygame.Surface((int(r * 4) + 2, int(r * 4) + 2), pygame.SRCALPHA)
        pygame.draw.circle(s, (*self.color, alpha), s.get_rect().center, r)
        surf.blit(s, (self.pos.x - s.get_width() / 2, self.pos.y - s.get_height() / 2),
                   special_flags=pygame.BLEND_RGBA_ADD)


class Ripple:
    __slots__ = ("pos", "life", "max_life", "color", "max_r")

    def __init__(self, pos, color, max_r=46):
        self.pos = pygame.Vector2(pos)
        self.max_life = 26
        self.life = self.max_life
        self.color = color
        self.max_r = max_r

    def update(self, dt_scale=1.0):
        self.life -= dt_scale

    def draw(self, surf):
        if self.life <= 0:
            return
        t = 1 - self.life / self.max_life
        r = 4 + self.max_r * t
        alpha = max(0, int(200 * (1 - t)))
        s = pygame.Surface((int(r * 2) + 4, int(r * 2) + 4), pygame.SRCALPHA)
        pygame.draw.circle(s, (*self.color, alpha), s.get_rect().center, r, width=2)
        surf.blit(s, (self.pos.x - s.get_width() / 2, self.pos.y - s.get_height() / 2),
                   special_flags=pygame.BLEND_RGBA_ADD)


class ComboText:
    __slots__ = ("pos", "text", "life", "max_life", "color")

    def __init__(self, pos, text, color):
        self.pos = pygame.Vector2(pos)
        self.text = text
        self.max_life = 45
        self.life = self.max_life
        self.color = color

    def update(self, dt_scale=1.0):
        self.pos.y -= 0.5 * dt_scale
        self.life -= dt_scale

    def draw(self, surf):
        if self.life <= 0:
            return
        t = self.life / self.max_life
        alpha = int(255 * t)
        img = FONT_MED.render(self.text, True, self.color)
        img.set_alpha(alpha)
        surf.blit(img, (self.pos.x - img.get_width() / 2, self.pos.y))


SPARKS = []
RIPPLES = []
COMBO_TEXTS = []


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


def clamp01(x):
    return max(0.0, min(1.0, x))


# --------------------------------------------------------------------------
# Camera: shake + tension-based zoom
# --------------------------------------------------------------------------
class Camera:
    def __init__(self):
        self.shake_mag = 0.0
        self.zoom = 1.0
        self.target_zoom = 1.0

    def kick(self, amount):
        self.shake_mag = min(14.0, self.shake_mag + amount)

    def update(self, tension):
        self.target_zoom = 1.0 + clamp01(tension) * 0.07
        self.zoom += (self.target_zoom - self.zoom) * 0.06
        self.shake_mag *= 0.88

    def offset(self):
        if self.shake_mag < 0.25:
            return pygame.Vector2(0, 0)
        return pygame.Vector2(random.uniform(-1, 1), random.uniform(-1, 1)) * self.shake_mag

    def apply(self, world_surf, dest_surf):
        zoom = self.zoom
        if abs(zoom - 1.0) < 0.001 and self.shake_mag < 0.25:
            dest_surf.blit(world_surf, (0, 0))
            return
        w, h = int(WIDTH * zoom), int(HEIGHT * zoom)
        scaled = pygame.transform.smoothscale(world_surf, (w, h))
        off = self.offset()
        x = (WIDTH - w) / 2 + off.x
        y = (HEIGHT - h) / 2 + off.y
        dest_surf.fill((0, 0, 0))
        dest_surf.blit(scaled, (x, y))


CAMERA = Camera()


# --------------------------------------------------------------------------
# Agent
# --------------------------------------------------------------------------
class Agent:
    def __init__(self, x, y, team, idx=0):
        self.pos = pygame.Vector2(x, y)
        ang = random.uniform(0, math.tau)
        self.vel = pygame.Vector2(math.cos(ang), math.sin(ang)) * random.uniform(1.0, 2.0)
        self.team = team  # "red" or "blue"
        self.idx = idx

        if team == "red":
            self.max_speed = random.uniform(2.0, 2.4)
            self.base_max_speed = self.max_speed
            self.max_force = 0.15
            self.radius = 4.0
            self.core = RED_CORE
            self.glow = RED_GLOW
        else:
            self.max_speed = random.uniform(2.3, 2.7)
            self.base_max_speed = self.max_speed
            self.max_force = 0.20
            self.radius = 4.6
            self.core = BLUE_CORE
            self.glow = BLUE_GLOW
            self.flank_side = 1 if idx % 2 == 0 else -1
            self.flank_phase = random.uniform(0, math.tau)

        self.alive = True
        self.dying = False
        self.alpha = 255.0
        self.scale = 1.0
        self.spin = 0.0
        self.trail = deque(maxlen=16)
        self.target = None
        self.wander_angle = random.uniform(0, math.tau)

        # danger / panic (red only)
        self.danger = 0.0
        self.dash_cooldown = 0
        self.dash_timer = 0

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

    def flank_seek(self, target):
        """Blue: curve in from an angle instead of beelining, for a coordinated feel."""
        to_target = target.pos - self.pos
        dist = to_target.length()
        if dist == 0:
            return pygame.Vector2(0, 0)
        direct_dir = to_target / dist
        perp = pygame.Vector2(-direct_dir.y, direct_dir.x) * self.flank_side
        curve_weight = clamp01(dist / 180) * 0.55
        desired_dir = direct_dir * (1 - curve_weight) + perp * curve_weight
        if desired_dir.length_squared() > 0:
            desired_dir = desired_dir.normalize()
        predicted = target.pos + target.vel * 10
        desired_pos = self.pos + desired_dir * max(30, dist * 0.6)
        blended = desired_pos.lerp(predicted, 0.35)
        return self.seek(blended)

    # -- lifecycle -----------------------------------------------------
    def apply(self, force, weight=1.0):
        self.vel += force * weight

    def move(self, dt_scale=1.0):
        self.vel = limit(self.vel, self.max_speed)
        self.pos += self.vel * dt_scale
        self.pos.x = max(4, min(WIDTH - 4, self.pos.x))
        self.pos.y = max(4, min(HEIGHT - 4, self.pos.y))
        self.trail.append(pygame.Vector2(self.pos))

    def start_dying(self):
        self.dying = True
        self.vel *= 0.3
        for _ in range(18):
            SPARKS.append(Spark(self.pos, self.core if random.random() > 0.4 else WHITE))
        RIPPLES.append(Ripple(self.pos, self.glow, max_r=50))

    def update_dying(self, dt_scale=1.0):
        self.alpha -= 6.5 * dt_scale
        self.scale = max(0.0, self.scale - 0.028 * dt_scale)
        self.spin += 0.25 * dt_scale
        self.pos += self.vel * dt_scale
        self.vel *= 0.95
        if self.alpha <= 0:
            self.alive = False

    # -- drawing ---------------------------------------------------------
    def draw_trail(self, surf):
        n = len(self.trail)
        if n < 2:
            return
        base_alpha = 100 if not self.dying else int(70 * max(0, self.alpha / 255))
        for i in range(1, n):
            t = i / n
            a = int(base_alpha * t)
            if a <= 0:
                continue
            width = max(1, int(2.4 * t))
            p1 = self.trail[i - 1]
            p2 = self.trail[i]
            pygame.draw.line(surf, (*self.glow, a), p1, p2, width)

    def draw_speed_streak(self, surf):
        speed = self.vel.length()
        thresh = self.max_speed * 0.75
        if speed < thresh:
            return
        t = clamp01((speed - thresh) / (self.max_speed * 0.5 + 0.001))
        direction = self.vel.normalize() if speed > 0 else pygame.Vector2(1, 0)
        length = 6 + 16 * t
        tail = self.pos - direction * length
        a = int(120 * t)
        pygame.draw.line(surf, (*self.glow, a), self.pos, tail, 2)

    def draw(self, surf, t):
        if not self.alive:
            return
        angle = wrap_angle_vec(self.vel) + (self.spin if self.dying else 0.0)

        # danger/dash pulsing aura scale
        pulse = 1.0
        if self.team == "red" and not self.dying:
            danger_pulse = 1.0 + 0.5 * self.danger * (0.6 + 0.4 * math.sin(t * 14))
            dash_pulse = 1.35 if self.dash_timer > 0 else 1.0
            pulse = max(danger_pulse, dash_pulse)

        size = self.radius * (2.4 if not self.dying else 2.4 * self.scale) * pulse
        if size <= 0.2:
            return

        p0 = pygame.Vector2(size, 0).rotate_rad(angle)
        p1 = pygame.Vector2(-size * 0.7, size * 0.62).rotate_rad(angle)
        p2 = pygame.Vector2(-size * 0.7, -size * 0.62).rotate_rad(angle)
        pts = [self.pos + p0, self.pos + p1, self.pos + p2]

        alpha = 255 if not self.dying else max(0, int(self.alpha))
        pad = int(size * 3) + 4
        glow_surf = pygame.Surface((pad * 2, pad * 2), pygame.SRCALPHA)
        center = pygame.Vector2(pad, pad)
        local_pts = [center + (p - self.pos) for p in pts]

        glow_boost = 1.0 + (0.6 * self.danger if self.team == "red" else 0.0)
        for k in range(3, 0, -1):
            glow_alpha = int(alpha * 0.14 * (4 - k) * glow_boost)
            scaled = []
            for lp in local_pts:
                v = lp - center
                scaled.append(center + v * (1 + k * 0.35))
            pygame.draw.polygon(glow_surf, (*self.glow, min(255, glow_alpha)), scaled)

        core_color = self.core
        if self.team == "red" and self.dash_timer > 0:
            core_color = WHITE

        pygame.draw.polygon(glow_surf, (*core_color, alpha), local_pts)
        pygame.draw.polygon(glow_surf, (*WHITE, min(alpha, 180)), local_pts, 1)

        surf.blit(glow_surf, (self.pos.x - pad, self.pos.y - pad), special_flags=pygame.BLEND_RGBA_ADD)


# --------------------------------------------------------------------------
# Simulation state
# --------------------------------------------------------------------------
class Simulation:
    STATE_RUNNING = "running"
    STATE_COUNTDOWN = "countdown"
    STATE_GAME_OVER = "game_over"

    def __init__(self):
        self.trail_surface = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.world_surface = pygame.Surface((WIDTH, HEIGHT))
        self.paused = False
        self.time_scale = 1.0
        self.slow_mo_timer = 0
        self.combo_count = 0
        self.combo_timer = 0
        self.state = Simulation.STATE_RUNNING
        self.countdown_timer = 0
        self.recorded_score = False
        self._reset_agents()

    def _reset_agents(self):
        self.reds = []
        self.blues = []
        self.start_time = pygame.time.get_ticks()
        self.recorded_score = False

        for i in range(NUM_RED):
            x = random.uniform(WIDTH * 0.2, WIDTH * 0.8)
            y = random.uniform(HEIGHT * 0.2, HEIGHT * 0.8)
            self.reds.append(Agent(x, y, "red", i))

        for i in range(NUM_BLUE):
            edge = random.choice(["top", "bottom", "left", "right"])
            if edge == "top":
                x, y = random.uniform(0, WIDTH), random.uniform(0, 30)
            elif edge == "bottom":
                x, y = random.uniform(0, WIDTH), random.uniform(HEIGHT - 30, HEIGHT)
            elif edge == "left":
                x, y = random.uniform(0, 30), random.uniform(0, HEIGHT)
            else:
                x, y = random.uniform(WIDTH - 30, WIDTH), random.uniform(0, HEIGHT)
            self.blues.append(Agent(x, y, "blue", i))

        SPARKS.clear()
        RIPPLES.clear()
        COMBO_TEXTS.clear()
        self.combo_count = 0
        self.combo_timer = 0
        self.state = Simulation.STATE_RUNNING

    def begin_restart(self):
        self.state = Simulation.STATE_COUNTDOWN
        self.countdown_timer = 3 * FPS

    # ---------------------------------------------------------------
    def register_kill(self, red_agent):
        red_agent.start_dying()
        CAMERA.kick(6 + min(6, self.combo_count))

        if self.combo_timer > 0:
            self.combo_count += 1
        else:
            self.combo_count = 1
        self.combo_timer = 75

        if self.combo_count >= 2:
            label = f"{self.combo_count}x STREAK"
            color = GOLD if self.combo_count < 5 else (255, 120, 255)
            COMBO_TEXTS.append(ComboText(red_agent.pos + pygame.Vector2(0, -18), label, color))

        alive_before = sum(1 for r in self.reds if r.alive and not r.dying)
        if alive_before == 1:
            # final kill -> trigger slow motion for cinematic finish
            self.slow_mo_timer = 90

    # ---------------------------------------------------------------
    def update(self):
        if self.paused:
            return

        if self.state == Simulation.STATE_COUNTDOWN:
            self.countdown_timer -= 1
            if self.countdown_timer <= 0:
                self._reset_agents()
            return

        # time scale (slow motion on final kill)
        if self.slow_mo_timer > 0:
            self.slow_mo_timer -= 1
            target = 0.15
        else:
            target = 1.0
        self.time_scale += (target - self.time_scale) * 0.15
        dt = self.time_scale

        if self.combo_timer > 0:
            self.combo_timer -= 1
        else:
            self.combo_count = 0

        alive_reds = [r for r in self.reds if r.alive and not r.dying]

        # ---- danger field for reds (used for panic + visuals) ----
        for r in alive_reds:
            nearest = min((b.pos.distance_to(r.pos) for b in self.blues), default=999)
            r.danger = clamp01(1 - nearest / 130)

        # ---- Blue: coordinated hunt (claim-based target split + flanking) ----
        claims = {}
        for b in self.blues:
            if alive_reds:
                def score(r):
                    d = b.pos.distance_to(r.pos)
                    c = claims.get(id(r), 0)
                    return d + c * 55

                target = min(alive_reds, key=score)
                claims[id(target)] = claims.get(id(target), 0) + 1
                b.target = target
                flank_f = b.flank_seek(target)
                b.apply(flank_f, 1.4)
            sep_f = b.separate(self.blues, 34)
            wall_f = b.wall_avoid(32)
            b.apply(sep_f, 1.1)
            b.apply(wall_f, 1.0)
            b.move(dt)

        # ---- Red: panic/regroup flee + flocking + last-stand dash ----
        for r in alive_reds:
            flee_total = pygame.Vector2(0, 0)
            threat_centroid = pygame.Vector2(0, 0)
            close_threats = 0
            for b in self.blues:
                flee_total += r.flee(b.pos, 120)
                d = r.pos.distance_to(b.pos)
                if d < 55:
                    close_threats += 1
                    threat_centroid += b.pos

            panic = r.danger
            sep_f = r.separate(alive_reds, 16)
            align_f, cohere_f = r.align_cohere(alive_reds, 44)
            wall_f = r.wall_avoid(50)
            wander_f = r.wander()

            # last-stand dash when nearly surrounded
            if r.dash_cooldown > 0:
                r.dash_cooldown -= 1
            if r.dash_timer > 0:
                r.dash_timer -= 1
                r.max_speed = r.base_max_speed * 1.9
            else:
                r.max_speed = r.base_max_speed

            if close_threats >= 2 and r.dash_cooldown <= 0:
                threat_centroid /= close_threats
                away = (r.pos - threat_centroid)
                if away.length_squared() > 0:
                    away = away.normalize()
                else:
                    away = pygame.Vector2(1, 0)
                r.vel += away * 3.2
                r.dash_cooldown = 100
                r.dash_timer = 14
                CAMERA.kick(2.5)

            r.apply(flee_total, 1.6 + panic * 1.2)
            r.apply(sep_f, 1.2)
            # panic scatters (less cohesion); safety regroups (more cohesion)
            r.apply(align_f, 0.5 * (1 - panic))
            r.apply(cohere_f, 0.25 * (1 - panic) + 0.05)
            r.apply(wall_f, 1.8)
            r.apply(wander_f, 0.6)
            r.move(dt)

        # ---- Dying reds ----
        for r in self.reds:
            if r.dying:
                r.update_dying(dt)

        # ---- Collisions ----
        for r in alive_reds:
            for b in self.blues:
                if r.pos.distance_to(b.pos) < (r.radius + b.radius) * 1.1:
                    self.register_kill(r)
                    break

        # ---- Particles ----
        for s in SPARKS:
            s.update(dt)
        SPARKS[:] = [s for s in SPARKS if s.life > 0]
        for rp in RIPPLES:
            rp.update(dt)
        RIPPLES[:] = [rp for rp in RIPPLES if rp.life > 0]
        for c in COMBO_TEXTS:
            c.update(dt)
        COMBO_TEXTS[:] = [c for c in COMBO_TEXTS if c.life > 0]

        for d in DUST:
            d.update()
        for n in NEBULAS:
            n.update(pygame.time.get_ticks() / 1000.0)

        # ---- tension metric for camera zoom ----
        close_encounters = 0
        for r in alive_reds:
            for b in self.blues:
                if r.pos.distance_to(b.pos) < 70:
                    close_encounters += 1
        tension = clamp01(close_encounters / 10)
        CAMERA.update(tension)

        if not any(r.alive for r in self.reds) and self.state == Simulation.STATE_RUNNING:
            self.state = Simulation.STATE_GAME_OVER
            if not self.recorded_score:
                elapsed = (pygame.time.get_ticks() - self.start_time) / 1000.0
                LEADERBOARD.append(elapsed)
                LEADERBOARD.sort(reverse=True)
                del LEADERBOARD[10:]
                self.recorded_score = True

    # ---------------------------------------------------------------
    def draw(self):
        t = pygame.time.get_ticks() / 1000.0
        world = self.world_surface
        world.blit(BACKGROUND, (0, 0))

        neb_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for n in NEBULAS:
            n.draw(neb_surf, t)
        world.blit(neb_surf, (0, 0))

        dust_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for d in DUST:
            d.draw(dust_surf)
        world.blit(dust_surf, (0, 0))

        # fade trail surface (persistent, drawn each frame)
        fade = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        fade.fill((8, 10, 20, 34))
        self.trail_surface.blit(fade, (0, 0), special_flags=pygame.BLEND_RGBA_SUB)

        for r in self.reds:
            if r.alive:
                r.draw_trail(self.trail_surface)
        for b in self.blues:
            b.draw_trail(self.trail_surface)

        world.blit(self.trail_surface, (0, 0))

        streak_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for r in self.reds:
            if r.alive and not r.dying:
                r.draw_speed_streak(streak_surf)
        for b in self.blues:
            b.draw_speed_streak(streak_surf)
        world.blit(streak_surf, (0, 0))

        ripple_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for rp in RIPPLES:
            rp.draw(ripple_surf)
        world.blit(ripple_surf, (0, 0))

        spark_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for s in SPARKS:
            s.draw(spark_surf)
        world.blit(spark_surf, (0, 0))

        for r in self.reds:
            r.draw(world, t)
        for b in self.blues:
            b.draw(world, t)

        draw_boundary_field(world, t)
        world.blit(SCANLINES, (0, 0))

        combo_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        for c in COMBO_TEXTS:
            c.draw(combo_surf)
        world.blit(combo_surf, (0, 0))

        # composite through camera (shake + tension zoom) to the real screen
        CAMERA.apply(world, screen)

        self.draw_hud()

        if self.state == Simulation.STATE_COUNTDOWN:
            self.draw_countdown()
        elif self.state == Simulation.STATE_GAME_OVER:
            self.draw_game_over()

    # ---------------------------------------------------------------
    def draw_hud(self):
        alive = sum(1 for r in self.reds if r.alive)
        elapsed = (pygame.time.get_ticks() - self.start_time) / 1000.0

        panel = pygame.Surface((220, 86), pygame.SRCALPHA)
        pygame.draw.rect(panel, (*PANEL_BG, 170), panel.get_rect(), border_radius=10)
        pygame.draw.rect(panel, (255, 255, 255, 40), panel.get_rect(), width=1, border_radius=10)
        screen.blit(panel, (12, 12))

        title = FONT_MED.render("CORNERED", True, WHITE)
        screen.blit(title, (22, 18))

        red_txt = FONT_SMALL.render(f"● Red survivors : {alive} / {NUM_RED}", True, RED_CORE)
        blue_txt = FONT_SMALL.render(f"● Blue hunters  : {NUM_BLUE}", True, BLUE_CORE)
        time_txt = FONT_SMALL.render(f"Time survived   : {elapsed:5.1f}s", True, WHITE)
        combo_txt = FONT_SMALL.render(
            f"Streak          : {self.combo_count}x" if self.combo_count else "Streak          : —",
            True, GOLD if self.combo_count else (140, 140, 150))
        screen.blit(red_txt, (22, 38))
        screen.blit(blue_txt, (22, 53))
        screen.blit(time_txt, (22, 68))
        screen.blit(combo_txt, (140, 18))

        help_txt = FONT_SMALL.render("SPACE pause   R restart   ESC quit", True, (200, 200, 210))
        screen.blit(help_txt, (WIDTH - help_txt.get_width() - 14, HEIGHT - 20))

    def draw_countdown(self):
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((5, 5, 10, 140))
        screen.blit(overlay, (0, 0))
        secs = self.countdown_timer // FPS + 1
        label = str(secs) if secs > 0 else "GO"
        img = FONT_HUGE.render(label, True, WHITE)
        screen.blit(img, img.get_rect(center=(WIDTH // 2, HEIGHT // 2)))

    def draw_game_over(self):
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((5, 5, 10, 150))
        screen.blit(overlay, (0, 0))

        elapsed = (pygame.time.get_ticks() - self.start_time) / 1000.0
        msg = FONT_BIG.render("ALL RED AGENTS ELIMINATED", True, RED_CORE)
        sub = FONT_MED.render(f"Survived for {elapsed:.1f}s — press R to restart", True, WHITE)
        screen.blit(msg, msg.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 60)))
        screen.blit(sub, sub.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 26)))

        board_title = FONT_MED.render("TOP SURVIVAL TIMES", True, GOLD)
        screen.blit(board_title, board_title.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 6)))
        for i, score in enumerate(LEADERBOARD[:5]):
            line = FONT_SMALL.render(f"{i + 1}.  {score:5.1f}s", True, WHITE)
            screen.blit(line, line.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 30 + i * 16)))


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
                    if sim.state != Simulation.STATE_COUNTDOWN:
                        sim.begin_restart()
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