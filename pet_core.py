"""桌宠配置、图片导入、动作与专注记录。"""

import json
import math
import time
from bisect import bisect_right
from dataclasses import asdict, dataclass, field
from datetime import datetime
from io import BytesIO
from itertools import accumulate
from pathlib import Path
from statistics import median
from tempfile import NamedTemporaryFile

from PIL import Image, ImageChops, ImageDraw, ImageOps, UnidentifiedImageError

from pet_outfits import (
    ACCESSORIES, ACCESSORY_ANCHORS, MAX_ACCESSORY_SCALE, MIN_ACCESSORY_SCALE,
    accessory_unit, draw_extra, layer, normalize_outfit,
)

MIN_SIZE = 84
MAX_SIZE = 240
DRAG_DISTANCE = 6
IDLE_SECONDS = 2.6
RESPONSE_SECONDS = 1.45
FRAME_INTERVAL_MS = 50
SPRITE_PADDING = .27
MOTION_FRAME_RATIO = 1 + 2 * SPRITE_PADDING
GIF_MAX_BYTES = 32 * 1024 * 1024
GIF_MAX_FRAMES = 600


@dataclass
class Settings:
    name: str = "团团"
    size: int = 144
    floating: bool = True
    remove_background: bool = True
    topmost: bool = True
    custom_image: bool = False
    gif: bool = False
    follow_gif: bool = True
    visible: bool = False
    x: int | None = None
    y: int | None = None
    minutes: int = 25
    pet_id: str = ""
    stroll: bool = False
    accessory: str = ""
    accessory_x: int = 500
    accessory_y: int = 500
    accessory_scale: int = 100
    outfit: list = field(default_factory=list)


@dataclass(frozen=True)
class FocusRecord:
    started_at: str
    seconds: int
    completed: bool


def settings_from_dict(saved):
    settings = Settings()
    if isinstance(saved, dict):
        for key, default in asdict(settings).items():
            value = saved.get(key, default)
            if default is None:
                if type(value) is int:
                    setattr(settings, key, value)
            elif type(value) is type(default):
                setattr(settings, key, value)
    settings.name = settings.name.strip()[:20] or "团团"
    settings.size = max(MIN_SIZE, min(MAX_SIZE, settings.size))
    settings.minutes = max(1, min(180, settings.minutes))
    if settings.accessory not in ACCESSORIES:
        settings.accessory = ""
        settings.accessory_x, settings.accessory_y = ACCESSORY_ANCHORS[""]
        settings.accessory_scale = 100
    settings.accessory_x = max(0, min(1000, settings.accessory_x))
    settings.accessory_y = max(0, min(1000, settings.accessory_y))
    settings.accessory_scale = max(MIN_ACCESSORY_SCALE, min(MAX_ACCESSORY_SCALE, settings.accessory_scale))
    settings.outfit = normalize_outfit(settings.outfit)
    return settings


def current_outfit(settings):
    if settings.outfit:
        return settings.outfit
    if settings.accessory:
        return [layer(settings.accessory, settings.accessory_x, settings.accessory_y, settings.accessory_scale)]
    return []


class Profile:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / "profile.json"
        self.image_path = self.folder / "custom-pet.png"

    def read(self):
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, UnicodeError, json.JSONDecodeError):
            return Settings(), []
        if not isinstance(payload, dict):
            return Settings(), []
        settings = settings_from_dict(payload.get("settings", {}))
        saved_records = payload.get("history")
        records = []
        if isinstance(saved_records, list):
            for item in saved_records:
                if not isinstance(item, dict):
                    continue
                started, seconds, completed = (item.get(key) for key in ("started_at", "seconds", "completed"))
                if not isinstance(started, str) or type(seconds) is not int or seconds < 0 or type(completed) is not bool:
                    continue
                try:
                    datetime.fromisoformat(started)
                except ValueError:
                    continue
                records.append(FocusRecord(started, seconds, completed))
        return settings, records

    def write(self, settings, history):
        content = json.dumps(
            {"settings": asdict(settings), "history": [asdict(record) for record in history]},
            ensure_ascii=False,
            indent=2,
        )
        write_atomic(self.path, content.encode("utf-8"))

    def media_path(self, gif=False):
        return self.image_path.with_suffix(".gif") if gif else self.image_path

    def save_image(self, image, gif=None):
        if gif is not None:
            write_atomic(self.media_path(True), gif)
        else:
            write_png(self.image_path, image)


def write_png(path, image):
    with BytesIO() as buffer:
        image.save(buffer, "PNG")
        write_atomic(path, buffer.getvalue())


def write_atomic(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            draft = Path(temporary.name)
            temporary.write(contents)
        draft.replace(path)
    finally:
        if draft is not None:
            draft.unlink(missing_ok=True)


def read_pet_image(path):
    try:
        with Image.open(path, formats=("PNG", "JPEG")) as source:
            if source.width * source.height > 16_000_000:
                raise ValueError("图片太大，请把它缩小到 1600 万像素以内。")
            image = ImageOps.exif_transpose(source).convert("RGBA")
    except Image.DecompressionBombError:
        raise ValueError("图片像素过多，请先缩小图片。") from None
    except (UnidentifiedImageError, OSError):
        raise ValueError("图片打不开，请选择有效的 JPG、JPEG、PNG 或 GIF 文件。") from None
    bounds = image.getchannel("A").getbbox()
    if bounds is None:
        raise ValueError("图片完全透明，请换一张有角色内容的 PNG。")
    return image.crop(bounds)


@dataclass
class PetMedia:
    frames: tuple
    durations: tuple = ()
    gif: bytes | None = None
    cutout_frames: dict = field(default_factory=dict, repr=False)
    attachment_anchors: dict = field(default_factory=dict, repr=False)

    @property
    def first(self):
        return self.frames[0]

    def gif_frame(self, index, cutout):
        image = self.frames[index]
        if cutout:
            if index not in self.cutout_frames:
                self.cutout_frames[index] = remove_plain_background(image, max_side=160, crop=False, by_row=True)
                if len(self.cutout_frames) > 48:
                    self.cutout_frames.pop(next(iter(self.cutout_frames)))
            image = self.cutout_frames[index]
        return image

    def attachment_anchor(self, index):
        if index not in self.attachment_anchors:
            frame = self.frames[index]
            if frame.getchannel("A").getextrema()[0] == 255:
                frame = self.gif_frame(index, True)
            self.attachment_anchors[index] = silhouette_anchor(frame)
        return self.attachment_anchors[index]


def silhouette_anchor(frame):
    """从角色透明轮廓计算画布中的头部与身体位置，位置用千分比表示。"""
    alpha = frame.getchannel("A")
    alpha.thumbnail((100, 100), Image.Resampling.BOX)
    mask = alpha.point([0 if value < 128 else 255 for value in range(256)])
    bounds = mask.getbbox()
    if bounds is None or mask.histogram()[255] >= .96 * mask.width * mask.height:
        return None
    left, top, right, bottom = bounds
    height = bottom - top
    if min(right - left, height) < 3:
        return None
    band_top = top + round(height * .13)
    band_bottom = max(band_top + 1, top + round(height * .45))
    head = mask.crop((0, band_top, mask.width, band_bottom))
    weights = head.resize((mask.width, 1), Image.Resampling.BOX).get_flattened_data()
    total = sum(weights)
    head_x = sum((x + .5) * weight for x, weight in enumerate(weights)) / total if total else (left + right) / 2
    return (
        (1000 * head_x / mask.width, 1000 * (top + height * .22) / mask.height),
        (500 * (left + right) / mask.width, 500 * (top + bottom) / mask.height),
    )


def read_pet_media(path):
    try:
        with Path(path).open("rb") as handle:
            if handle.read(6) not in (b"GIF87a", b"GIF89a"):
                return PetMedia((read_pet_image(path),))
            handle.seek(0)
            encoded = handle.read(GIF_MAX_BYTES + 1)
        if len(encoded) > GIF_MAX_BYTES:
            raise ValueError("GIF 文件太大，请缩小到 32 MB 以内。")
        with Image.open(BytesIO(encoded), formats=("GIF",)) as gif:
            count = gif.n_frames
            pixels = gif.width * gif.height
            if count > GIF_MAX_FRAMES or pixels > 16_000_000 or pixels * count > 250_000_000:
                raise ValueError("GIF 的尺寸或帧数过大，请先缩小图片或缩短动画。")
            side = min(360, math.isqrt(24_000_000 // count))
            frames, durations, boxes = [], [], []
            for index in range(count):
                gif.seek(index)
                frame = gif.convert("RGBA")
                frame.thumbnail((side, side), Image.Resampling.LANCZOS)
                frames.append(frame)
                boxes.append(frame.getbbox())
                durations.append(max(20, gif.info.get("duration", 100)))
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, EOFError):
        raise ValueError("图片打不开，请选择有效的 JPG、JPEG、PNG 或 GIF 文件。") from None
    visible = [box for box in boxes if box]
    if not visible:
        raise ValueError("GIF 完全透明，请换一张有内容的图片。")
    bounds = (min(box[0] for box in visible), min(box[1] for box in visible),
              max(box[2] for box in visible), max(box[3] for box in visible))
    if bounds != (0, 0, *frames[0].size):
        frames = [frame.crop(bounds) for frame in frames]
    return PetMedia(tuple(frames), tuple(durations), encoded)


def fit_pet(image, size):
    ratio = size / max(image.size)
    dimensions = [max(1, round(length * ratio)) for length in image.size]
    return image.resize(dimensions, Image.Resampling.LANCZOS)


def median_color(samples):
    return tuple(round(median(channel)) for channel in zip(*samples))


def row_background(rgb, tolerance):
    """两侧颜色相近时，逐行估计背景，兼容视频中的横向色带。"""
    width, height = rgb.size
    rails = max(1, min(6, width // 30))
    pixels = rgb.load()
    observed = {}
    for y in range(height):
        left = median_color([pixels[x, y] for x in range(rails)])
        right = median_color([pixels[x, y] for x in range(width - rails, width)])
        if max(abs(a - b) for a, b in zip(left, right)) <= tolerance * .6:
            observed[y] = tuple(round((a + b) / 2) for a, b in zip(left, right))

    if len(observed) < .85 * height:
        return None
    known = list(observed)
    for y in range(height):
        if y not in observed:
            index = bisect_right(known, y)
            above = known[max(0, index - 1)]
            below = known[min(index, len(known) - 1)]
            ratio = (y - above) / (below - above) if below != above else 0
            observed[y] = tuple(round(a + (b - a) * ratio) for a, b in zip(observed[above], observed[below]))
    strip = Image.new("RGB", (1, height))
    strip.putdata([observed[y] for y in range(height)])
    return strip.resize(rgb.size, Image.Resampling.NEAREST)


def solid_background(rgb, tolerance):
    width, height = rgb.size
    pixels = rgb.load()
    edge = []
    for x in range(0, width, max(1, width // 120)):
        edge.extend((pixels[x, 0], pixels[x, height - 1]))
    for y in range(0, height, max(1, height // 120)):
        edge.extend((pixels[0, y], pixels[width - 1, y]))
    background = median_color(edge)
    similar = sum(max(abs(a - b) for a, b in zip(pixel, background)) <= tolerance for pixel in edge)
    if similar / len(edge) < .60:
        return None
    return Image.new("RGB", rgb.size, background)


def remove_plain_background(source, tolerance=34, *, max_side=720, crop=True, by_row=False):
    """只移除与图片边缘相连的近似底色，保留角色内部的同色区域。"""
    if source.getchannel("A").getextrema()[0] < 255:
        return source

    image = source.copy()
    image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    width, height = image.size
    if min(width, height) < 3:
        return source
    rgb = image.convert("RGB")
    background = row_background(rgb, tolerance) if by_row else None
    if background is None:
        background = solid_background(rgb, tolerance)
    if background is None:
        return source

    red, green, blue = ImageChops.difference(rgb, background).split()
    difference = ImageChops.lighter(red, ImageChops.lighter(green, blue))
    candidates = difference.point([255 if level <= tolerance else 0 for level in range(256)])
    padded = Image.new("L", (width + 2, height + 2), 255)
    padded.paste(candidates, (1, 1))
    ImageDraw.floodfill(padded, (0, 0), 128)
    alpha = padded.crop((1, 1, width + 1, height + 1)).point([0 if level == 128 else 255 for level in range(256)])
    opaque = alpha.histogram()[255]
    if not opaque or opaque > .95 * width * height:
        return source

    alpha = remove_small_components(alpha)
    bounds = alpha.getbbox()
    if bounds is None:
        return source
    image.putalpha(alpha)
    return image.crop(bounds) if crop else image.resize(source.size, Image.Resampling.BICUBIC)


def remove_small_components(alpha):
    """过滤和角色分离的小碎点，保留相对较大的独立部分。"""
    width, height = alpha.size
    remaining = bytearray(alpha.tobytes())
    components = []
    for start, value in enumerate(remaining):
        if not value:
            continue
        component = [start]
        remaining[start] = 0
        for index in component:
            row, column = divmod(index, width)
            if column > 0 and remaining[index - 1]:
                remaining[index - 1] = 0
                component.append(index - 1)
            if column + 1 < width and remaining[index + 1]:
                remaining[index + 1] = 0
                component.append(index + 1)
            if row > 0 and remaining[index - width]:
                remaining[index - width] = 0
                component.append(index - width)
            if row + 1 < height and remaining[index + width]:
                remaining[index + width] = 0
                component.append(index + width)
        components.append(component)
    if len(components) < 2:
        return alpha
    largest = max(map(len, components))
    minimum = max(1, min(1200, round(largest * .024)))
    mask = bytearray(width * height)
    for component in components:
        if len(component) >= minimum:
            for index in component:
                mask[index] = 255
    return Image.frombytes("L", alpha.size, bytes(mask))


def passed_drag_threshold(dx, dy):
    return dx * dx + dy * dy >= DRAG_DISTANCE * DRAG_DISTANCE


def walk_step(position, direction, limit, distance):
    target = position + direction * distance
    if target <= 0:
        return 0, 1
    if target >= limit:
        return limit, -1
    return target, direction


def draw_accessory(image, kind, x, y, unit):
    if not kind:
        return
    draw = ImageDraw.Draw(image)

    def points(*coordinates):
        return [(x + a * unit, y + b * unit) for a, b in coordinates]

    def box(a, b, c, d):
        return x + a * unit, y + b * unit, x + c * unit, y + d * unit

    edge = max(1, round(unit * .13))
    if kind == "hat":
        draw.rounded_rectangle(box(-1.01, -.89, 1.01, .49), radius=unit * .53, fill="#b67c62", outline="#63463d", width=edge)
        draw.rounded_rectangle(box(-.96, -.13, .96, .36), radius=unit * .22, fill="#efe0ba")
        draw.rounded_rectangle(box(-1.40, .29, 1.40, .63), radius=unit * .16, fill="#995e52", outline="#63463d", width=edge)
        draw.ellipse(box(.49, -.09, .80, .23), fill="#f8c96c", outline="#8d6643", width=edge)
    elif kind == "star_clip":
        draw.line(points((-.99, .53), (.91, .23)), fill="#ac7650", width=edge * 3)
        star = []
        for index in range(10):
            angle = -math.pi / 2 + math.pi * index / 5
            radius = .86 if index % 2 == 0 else .40
            star.append((radius * math.cos(angle), radius * math.sin(angle)))
        draw.polygon(points(*star), fill="#ffce6c", outline="#aa713f", width=edge)
        draw.ellipse(box(-.28, -.37, -.02, -.10), fill="#fff3be")
    elif kind == "bow_clip":
        draw.line(points((-.99, .29), (1.01, -.03)), fill="#934b69", width=edge * 2)
        for side in (-1, 1):
            wing = points((0, -.06), (side * .91, -.61), (side * 1.06, -.29), (side * .99, .48), (side * .61, .52))
            draw.polygon(wing, fill="#f19eb1", outline="#a45072", width=edge)
            draw.line(points((side * .59, -.14), (side * .29, -.03)), fill="#bd6383", width=edge)
        draw.rounded_rectangle(box(-.24, -.32, .24, .33), radius=unit * .18, fill="#dd7294", outline="#a45072", width=edge)
    elif kind == "bell":
        draw.line(points((0, -.58), (0, -.87)), fill="#99612a", width=edge * 2)
        draw.ellipse(box(-.64, -.57, .64, .59), fill="#f1bf54", outline="#99612a", width=edge)
        draw.line(points((-.42, .19), (.42, .19)), fill="#99612a", width=edge)
        draw.ellipse(box(-.09, .29, .09, .44), fill="#99612a")
    else:
        draw_extra(draw, kind, unit, edge, box, points)


def pet_canvas(image, size, pad, outfit):
    fitted = fit_pet(image, size)
    canvas = Image.new("RGBA", (fitted.width + 2 * pad, fitted.height + 2 * pad))
    canvas.paste(fitted, (pad, pad))
    for item in outfit:
        draw_accessory(
            canvas, item["kind"], pad + fitted.width * item["x"] / 1000,
            pad + fitted.height * item["y"] / 1000, accessory_unit(fitted.size, item["scale"]),
        )
    return canvas


class PetAnimation:
    """用固定画布和变形网格制作待机帧与点击回应帧。"""

    def __init__(self, image, size, accessory=("", 500, 500), accessory_scale=100, *, outfit=None):
        self.pad = max(3, round(size * SPRITE_PADDING))
        kind, x, y = accessory
        pieces = [layer(kind, x, y, accessory_scale)] if outfit is None else outfit
        self.still = pet_canvas(image, size, self.pad, pieces)
        self.width, self.height = self.still.width - 2 * self.pad, self.still.height - 2 * self.pad
        self.columns = self._marks(self.width)
        self.rows = self._marks(self.height)
        self.cache = {}

    def _marks(self, length):
        return sorted({0, length + 2 * self.pad, *(self.pad + round(length * value) for value in (0, .17, .34, .50, .67, .83, 1))})

    def frame(self, elapsed, response=False):
        duration = RESPONSE_SECONDS if response else IDLE_SECONDS
        steps = 21 if response else 30
        if response and (elapsed <= 0 or elapsed >= duration):
            return self.still
        step = int((elapsed % duration) * steps / duration)
        key = response, step
        if key not in self.cache:
            self.cache[key] = self._render(step / steps, response)
            if len(self.cache) > 64:
                self.cache.pop(next(iter(self.cache)))
        return self.cache[key]

    def _render(self, phase, response):
        if response:
            ease = math.sin(math.pi * phase)
            sway = .89 * math.sin(4 * math.pi * phase) * ease
            wave = .67 * math.sin(5 * math.pi * phase) * ease
            tail = math.sin(4 * math.pi * phase) * ease
        else:
            sway = .66 * math.sin(math.tau * phase)
            wave = 0
            tail = .68 * math.sin(math.tau * phase + .65)

        points = {}
        for y in self.rows:
            for x in self.columns:
                if x in (0, self.still.width) or y in (0, self.still.height):
                    points[x, y] = (x, y)
                    continue
                nx, ny = (x - self.pad) / self.width, (y - self.pad) / self.height
                head = max(0, 1 - abs(ny - .18) / .54)
                arm = max(0, 1 - abs(nx - .35) / .37) * max(0, 1 - abs(ny - .55) / .33)
                right_side = max(0, (nx - .57) / .43) * max(0, 1 - abs(ny - .83) / .36)
                dx = self.width * (.145 * sway * head + .04 * wave * arm + .112 * tail * right_side)
                dy = self.height * (.10 * sway * head * (nx - .52) - .138 * wave * arm + .086 * tail * right_side)
                points[x, y] = (x - dx, y - dy)
        mesh = []
        for y1, y2 in zip(self.rows, self.rows[1:]):
            for x1, x2 in zip(self.columns, self.columns[1:]):
                quad = points[x1, y1] + points[x1, y2] + points[x2, y2] + points[x2, y1]
                mesh.append(((x1, y1, x2, y2), quad))
        return self.still.transform(self.still.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)


class GifAnimation:
    def __init__(self, media, size, outfit, cutout, follow=True):
        self.media = media
        self.size = size
        self.outfit = outfit
        self.cutout = cutout
        self.follow = follow
        self.pad = max(3, round(size * SPRITE_PADDING))
        self.ends = tuple(accumulate(media.durations))
        self.still = pet_canvas(media.gif_frame(0, cutout), size, self.pad, outfit)
        self.width, self.height = self.still.width - 2 * self.pad, self.still.height - 2 * self.pad
        self.cache = {}

    def frame(self, elapsed):
        return self.frame_at(self.index_at(elapsed))

    def index_at(self, elapsed):
        return bisect_right(self.ends, (elapsed * 1000) % self.ends[-1])

    def outfit_at(self, index):
        if not self.follow or not self.outfit or index == 0:
            return self.outfit
        before = self.media.attachment_anchor(0)
        current = self.media.attachment_anchor(index) if before is not None else None
        if current is None:
            return self.outfit

        result = []
        for item in self.outfit:
            part = 1 if item["kind"] == "bell" else 0
            x, y = current[part]
            origin_x, origin_y = before[part]
            result.append({**item, "x": item["x"] + round(x - origin_x), "y": item["y"] + round(y - origin_y)})
        return result

    def frame_at(self, index):
        if index == 0:
            return self.still
        if index not in self.cache:
            self.cache[index] = pet_canvas(
                self.media.gif_frame(index, self.cutout), self.size, self.pad, self.outfit_at(index),
            )
            if len(self.cache) > 46:
                self.cache.pop(next(iter(self.cache)))
        return self.cache[index]


class FocusClock:
    def __init__(self, monotonic=time.monotonic, now=datetime.now):
        self._monotonic = monotonic
        self._now = now
        self._started = None
        self._wall_time = None
        self._duration = 0

    @property
    def running(self):
        return self._started is not None

    def start(self, seconds):
        if self.running:
            return False
        if seconds < 1:
            raise ValueError("专注时长必须大于零。")
        self._started = self._monotonic()
        self._wall_time = self._now()
        self._duration = seconds
        return True

    def remaining(self):
        if not self.running:
            return 0
        return max(0, math.ceil(self._duration - (self._monotonic() - self._started)))

    def finish(self):
        if not self.running:
            return None
        elapsed = max(0, self._monotonic() - self._started)
        record = FocusRecord(
            self._wall_time.isoformat(timespec="seconds"),
            min(self._duration, math.floor(elapsed)),
            elapsed >= self._duration,
        )
        self._started = None
        return record


def today_summary(records, today):
    relevant = [record for record in records if datetime.fromisoformat(record.started_at).date() == today]
    return len(relevant), sum(record.seconds for record in relevant)
