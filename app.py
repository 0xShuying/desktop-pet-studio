"""桌宠工坊的 Windows 桌面界面。"""

import argparse
import os
import sys
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import Image, ImageChops, ImageTk

from pet_core import (
    FRAME_INTERVAL_MS, MAX_SIZE, MIN_SIZE, MOTION_FRAME_RATIO, RESPONSE_SECONDS, FocusClock,
    GifAnimation, PetAnimation, Profile, current_outfit, passed_drag_threshold, read_pet_media,
    remove_plain_background, today_summary, walk_step,
)
from pet_data import DeskData
from pet_outfits import normalize_outfit
from pet_windows import PetWindows

ASSETS = Path(__file__).resolve().parent / "assets"
FONT = "Microsoft YaHei UI"
BG = "#f3f1fa"
CARD = "#ffffff"
INK = "#29223e"
MUTED = "#5e5673"
BORDER = "#e1daee"
ACCENT = "#6544a3"
ACCENT_HOVER = "#503485"
ACCENT_SOFT = "#eee7fa"
PREVIEW_BG = "#eeeafa"
KEY_COLORS = ("#ff00ff", "#01ff02", "#041def", "#fe01b7")


def label(parent, value, size=10, color=INK, weight="normal", bg=CARD, **options):
    return tk.Label(parent, text=value, fg=color, bg=bg, font=(FONT, size, weight), **options)


def button(parent, title, action, primary=False):
    return tk.Button(
        parent, text=title, command=action, font=(FONT, 10, "bold"), cursor="hand2",
        bg=ACCENT if primary else ACCENT_SOFT, fg="white" if primary else ACCENT_HOVER,
        activebackground=ACCENT_HOVER if primary else "#e5d9f7",
        activeforeground="white" if primary else ACCENT_HOVER,
        borderwidth=0, padx=14, pady=6, highlightthickness=0,
    )


def format_duration(seconds):
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} 小时 {minutes} 分 {seconds} 秒" if hours else f"{minutes} 分 {seconds} 秒"


def transparent_sprite(image, key=None):
    """为 Windows 色键生成实色透明边缘，并选择图案中没有的键色。"""
    fixed_key = key is not None
    if not fixed_key:
        colors = set(image.convert("RGB").get_flattened_data())
        for key in KEY_COLORS:
            if tuple(bytes.fromhex(key[1:])) not in colors:
                break
        else:
            for value in range(len(colors) + 1):
                if tuple(value.to_bytes(3, "big")) not in colors:
                    key = f"#{value:06x}"
                    break
    rgb = tuple(bytes.fromhex(key[1:]))
    matte = Image.new("RGB", image.size, rgb)
    alpha_band = image.getchannel("A")
    threshold = max(1, min(92, alpha_band.getextrema()[1]))
    mask = alpha_band.point(lambda alpha: 255 if alpha >= threshold else 0)
    matte.paste(image, mask=mask)
    if fixed_key:
        red, green, blue = ImageChops.difference(matte, Image.new("RGB", image.size, rgb)).split()
        same_color = ImageChops.lighter(red, ImageChops.lighter(green, blue)).point([255] + [0] * 255)
        collision = ImageChops.multiply(same_color, mask)
        alternate = (*rgb[:2], rgb[2] ^ 1)
        matte.paste(alternate, mask=collision)
    return matte, key


def current_frame(animation, now, response_started, idle_started, idle):
    if isinstance(animation, GifAnimation):
        return animation.frame(now - idle_started) if idle else animation.still
    if response_started is not None and now - response_started < RESPONSE_SECONDS:
        return animation.frame(now - response_started, response=True)
    if idle:
        return animation.frame(now - idle_started)
    return animation.still


def frame_photo(frames, frame, master, color_key=None):
    frame_id = id(frame)
    if frame_id not in frames:
        sprite = transparent_sprite(frame, color_key)[0] if color_key else frame
        frames[frame_id] = (frame, ImageTk.PhotoImage(sprite, master=master))
        if len(frames) > 46:
            frames.pop(next(iter(frames)))
    return frames[frame_id][1]


def display_image(media, settings):
    if media.gif is not None:
        return media.gif_frame(0, settings.remove_background)
    if settings.custom_image and settings.remove_background:
        return remove_plain_background(media.first)
    return media.first


def make_animation(media, image, settings, size, outfit=None, follow=None):
    pieces = current_outfit(settings) if outfit is None else outfit
    if media.gif is not None:
        follow = settings.follow_gif if follow is None else follow
        return GifAnimation(media, size, pieces, settings.remove_background, follow)
    return PetAnimation(image, size, outfit=pieces)


class DesktopPet:
    def __init__(self, studio, *, companion=None):
        self.studio = studio
        self.is_second = companion is not None
        self.settings = studio.settings if companion is None else companion[0]
        self.media = None if companion is None else companion[1]
        self.image = None if companion is None else display_image(self.media, self.settings)
        self.window = tk.Toplevel(studio.root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.title("桌面桌宠")
        self.surface = tk.Canvas(self.window, borderwidth=0, highlightthickness=0, cursor="hand2")
        self.surface.pack()
        self.item = self.surface.create_image(0, 0, anchor="nw")
        self.surface.bind("<ButtonPress-1>", self.press)
        self.surface.bind("<B1-Motion>", self.move)
        self.surface.bind("<ButtonRelease-1>", self.release)
        self.surface.bind("<Button-3>", self.open_menu)
        self.press_point = None
        self.dragging = False
        self.response_started = None
        self.idle_started = time.monotonic()
        self.animation_job = None
        self.update_appearance()
        self.walk_direction = -1 if self.x > self.window.winfo_screenwidth() // 2 else 1
        self.reset_walk()

    def update_appearance(self):
        if self.is_second:
            self.motion = make_animation(self.media, self.image, self.settings, self.settings.size)
        else:
            self.motion = self.studio.animation(self.settings.size)
        self.window.title(f"桌面桌宠 · {self.settings.name}")
        self.idle_started = time.monotonic()
        self.width, self.height = self.motion.still.size
        self.photos = {}
        self.color_key = None
        self.window.attributes("-topmost", self.settings.topmost)
        if sys.platform == "win32":
            sprite, key = transparent_sprite(self.motion.still)
            self.color_key = key
            self.window.configure(bg=key)
            self.surface.configure(bg=key)
            self.window.attributes("-transparentcolor", key)
        else:
            sprite = self.motion.still
            self.surface.configure(bg=PREVIEW_BG)
        self.photos[id(self.motion.still)] = (self.motion.still, ImageTk.PhotoImage(sprite, master=self.window))
        self.surface.configure(width=self.width, height=self.height)
        self.frame_id = None
        self.show_frame(self.motion.still)
        screen_w = self.window.winfo_screenwidth()
        screen_h = self.window.winfo_screenheight()
        x = screen_w - self.width - 56 if self.settings.x is None else self.settings.x
        y = screen_h - self.height - 94 if self.settings.y is None else self.settings.y
        self.place(x, y)

    def place(self, x, y):
        max_x = max(0, self.window.winfo_screenwidth() - self.width)
        max_y = max(0, self.window.winfo_screenheight() - self.height - 48)
        self.x = max(0, min(max_x, x))
        self.y = max(0, min(max_y, y))
        self.window.geometry(f"{self.width}x{self.height}+{self.x}+{self.y}")
        if self.studio.pet is self:
            self.studio.tools.sync_memo()

    def place_beside(self, other):
        if other is None:
            return
        if (self.x + self.width <= other.x or other.x + other.width <= self.x
                or self.y + self.height <= other.y or other.y + other.height <= self.y):
            return
        gap = 14
        candidates = (
            (other.x - self.width - gap, other.y), (other.x + other.width + gap, other.y),
            (other.x, other.y - self.height - gap), (other.x, other.y + other.height + gap),
        )
        max_x = self.window.winfo_screenwidth() - self.width
        max_y = self.window.winfo_screenheight() - self.height - 48
        for x, y in candidates:
            if 0 <= x <= max_x and 0 <= y <= max_y:
                self.place(x, y)
                break

    def is_focusing(self):
        return not self.is_second and self.studio.clock.running

    def reset_walk(self, now=None):
        self.walk_due = (time.monotonic() if now is None else now) + 1.5
        self.walk_until = 0

    def walk(self, now):
        if not self.settings.stroll or self.is_focusing() or self.press_point is not None:
            self.reset_walk(now)
            return
        if now < self.walk_due:
            return
        if self.walk_until == 0:
            self.walk_until = now + 2
        if now >= self.walk_until:
            self.walk_due = now + 4
            self.walk_until = 0
            return
        limit = max(0, self.window.winfo_screenwidth() - self.width)
        x, self.walk_direction = walk_step(self.x, self.walk_direction, limit, 3)
        if x != self.x:
            self.place(x, self.y)

    def show(self):
        self.window.deiconify()
        if self.settings.topmost:
            self.window.lift()
        self.animate()

    def animate(self):
        now = time.monotonic()
        idle = self.settings.floating and not self.is_focusing() and self.press_point is None
        self.show_frame(current_frame(self.motion, now, self.response_started, self.idle_started, idle))
        self.walk(now)
        delay = 20 if isinstance(self.motion, GifAnimation) else FRAME_INTERVAL_MS
        self.animation_job = self.window.after(delay, self.animate)

    def show_frame(self, frame):
        frame_id = id(frame)
        if self.frame_id == frame_id:
            return
        photo = frame_photo(self.photos, frame, self.window, self.color_key)
        self.surface.itemconfigure(self.item, image=photo)
        self.frame_id = frame_id

    def press(self, event):
        self.press_point = event.x_root, event.y_root, self.x, self.y
        self.dragging = False

    def move(self, event):
        if self.press_point is None:
            return
        root_x, root_y, x, y = self.press_point
        dx, dy = event.x_root - root_x, event.y_root - root_y
        if self.dragging or passed_drag_threshold(dx, dy):
            self.dragging = True
            self.response_started = None
            self.place(x + dx, y + dy)

    def release(self, event):
        if self.press_point is None:
            return
        self.move(event)
        self.press_point = None
        if self.dragging:
            self.studio.remember_position(self)
        else:
            self.response_started = time.monotonic()
        self.dragging = False

    def open_menu(self, event):
        menu = tk.Menu(self.window, tearoff=False, font=(FONT, 10))
        menu.add_command(label="打开桌宠工坊", command=self.studio.show_settings)
        menu.add_command(label="桌宠便签", command=self.studio.tools.memo)
        menu.add_command(label="桌宠收藏夹", command=self.studio.tools.collection)
        menu.add_command(
            label="结束专注并保存" if self.studio.clock.running else "开始专注",
            command=self.studio.toggle_focus,
        )
        menu.add_separator()
        options = (("始终置顶", "topmost"), ("待机动画", "floating"), ("自动散步", "stroll"))
        for text, field in options:
            if self.is_second:
                value = tk.BooleanVar(master=menu, value=getattr(self.settings, field))
                menu.add_checkbutton(label=text, variable=value,
                                     command=lambda name=field, checked=value: self.change_option(name, checked.get()))
            else:
                menu.add_checkbutton(label=text, variable=getattr(self.studio, f"{field}_var"),
                                     command=self.studio.change_options)
        menu.add_command(label="收回这只桌宠", command=self.studio.hide_second if self.is_second else self.studio.hide_pet)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def destroy(self):
        if self.animation_job is not None:
            self.window.after_cancel(self.animation_job)
        self.window.destroy()

    def change_option(self, field, value):
        setattr(self.settings, field, value)
        if field == "topmost":
            self.window.attributes("-topmost", value)
            if value:
                self.window.lift()
        elif field == "stroll":
            self.reset_walk()
        self.studio.remember_position(self)


class Studio:
    def __init__(self, root, folder):
        self.root = root
        self.profile = Profile(folder)
        self.settings, self.history = self.profile.read()
        self.desk = DeskData(folder)
        self.tools = PetWindows(self)
        self.clock = FocusClock()
        self.pet = None
        self.second = None
        self.save_job = None
        self.restore_job = None
        self.loading = False
        self.preview_size = None
        self.media = self.initial_media()
        self.settings.gif = self.media.gif is not None
        self.image = self.image_for_display()

        self.name_var = tk.StringVar(value=self.settings.name)
        self.size_var = tk.IntVar(value=self.settings.size)
        self.minutes_var = tk.StringVar(value=str(self.settings.minutes))
        self.topmost_var = tk.BooleanVar(value=self.settings.topmost)
        self.floating_var = tk.BooleanVar(value=self.settings.floating)
        self.stroll_var = tk.BooleanVar(value=self.settings.stroll)
        self.cutout_var = tk.BooleanVar(value=self.settings.remove_background)

        self.build()
        self.refresh_preview()
        self.refresh_focus()
        self.preview_job = self.root.after(FRAME_INTERVAL_MS, self.animate_preview)
        self.focus_job = self.root.after(250, self.tick)
        if self.settings.visible or self.desk.second_pet_id:
            self.restore_job = self.root.after(160, self.restore_pets)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def initial_media(self):
        if self.settings.pet_id in self.desk.companions:
            try:
                return self.desk.load_media(self.settings.pet_id)[1]
            except ValueError:
                pass
        self.settings.pet_id = ""
        if self.settings.custom_image:
            try:
                return read_pet_media(self.profile.media_path(self.settings.gif))
            except ValueError:
                self.settings.custom_image = False
        return read_pet_media(ASSETS / "tuantuan.png")

    def image_for_display(self):
        return display_image(self.media, self.settings)

    def animation(self, size, outfit=None, follow=None):
        return make_animation(self.media, self.image, self.settings, size, outfit, follow)

    def build(self):
        root = self.root
        root.title("桌宠工坊")
        root.configure(bg=BG)
        root.geometry("870x675")
        root.minsize(780, 630)
        if sys.platform == "win32":
            root.option_add("*Font", (FONT, 10))
        wrap = tk.Frame(root, bg=BG, padx=24, pady=18)
        wrap.pack(fill="both", expand=True)
        header = tk.Frame(wrap, bg=BG)
        header.pack(fill="x", pady=(0, 16))
        label(header, "桌宠工坊", 23, weight="bold", bg=BG).pack(anchor="w")
        label(header, "导入自己的角色，让它在桌面上陪你。", 10, MUTED, bg=BG).pack(anchor="w", pady=(4, 0))

        body = tk.Frame(wrap, bg=BG)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=4, uniform="workspace")
        body.columnconfigure(1, weight=5, uniform="workspace")
        body.rowconfigure(0, weight=1)
        preview = self.card(body)
        preview.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        controls = self.card(body)
        controls.grid(row=0, column=1, sticky="nsew")
        self.build_preview(preview)
        self.build_settings(controls)

        focus = self.card(wrap)
        focus.pack(fill="x", pady=(14, 0))
        self.build_focus(focus)

    def card(self, parent):
        return tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1, padx=16, pady=13)

    def build_preview(self, parent):
        label(parent, "角色预览", 13, weight="bold").pack(anchor="w", pady=(0, 8))
        self.preview = tk.Canvas(parent, bg=PREVIEW_BG, height=222, highlightthickness=0)
        self.preview.pack(fill="both", expand=True)
        self.preview_ring = self.preview.create_oval(0, 0, 0, 0, fill="#e2d9f5", outline="")
        self.preview_item = self.preview.create_image(0, 0)
        self.preview_frame_id = None
        self.preview.bind("<Configure>", lambda _event: self.draw_preview())
        self.preview.bind("<Button-1>", self.preview_response)
        self.preview.configure(cursor="hand2")
        self.preview_start = None
        self.preview_idle = time.monotonic()
        bottom = tk.Frame(parent, bg=CARD)
        bottom.pack(fill="x", pady=(10, 0))
        self.pet_name = label(bottom, self.settings.name, 11, weight="bold", wraplength=165, justify="left")
        self.pet_name.pack(side="left")
        label(bottom, "点击试播动作", 9, MUTED).pack(side="right")

    def build_settings(self, parent):
        label(parent, "桌宠设置", 13, weight="bold").pack(anchor="w", pady=(0, 10))
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x")
        button(row, "选择图片", self.choose_image).pack(side="left", padx=(0, 8))
        button(row, "恢复示例", self.use_example).pack(side="left")
        tk.Checkbutton(
            row, text="抠掉纯色背景", variable=self.cutout_var, command=self.change_cutout,
            bg=CARD, fg=INK, activebackground=CARD, activeforeground=INK, selectcolor=ACCENT_SOFT,
            font=(FONT, 10), borderwidth=0, highlightthickness=0, cursor="hand2",
        ).pack(side="left", padx=(10, 0))
        self.image_label = label(parent, "", 9, MUTED)
        self.image_label.pack(anchor="w", pady=(5, 9))

        name_row = tk.Frame(parent, bg=CARD)
        name_row.pack(fill="x", pady=(0, 8))
        label(name_row, "名字", 10, weight="bold").pack(side="left", padx=(0, 12))
        name_input = tk.Entry(
            name_row, textvariable=self.name_var, bg="#f8f6fc", fg=INK, insertbackground=INK,
            relief="flat", highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT,
            font=(FONT, 10),
        )
        name_input.pack(side="left", fill="x", expand=True, ipady=4)
        self.name_var.trace_add("write", self.name_changed)

        size_row = tk.Frame(parent, bg=CARD)
        size_row.pack(fill="x")
        label(size_row, "大小", 10, weight="bold").pack(side="left", padx=(0, 8))
        scale = tk.Scale(
            size_row, from_=MIN_SIZE, to=MAX_SIZE, orient="horizontal", variable=self.size_var,
            showvalue=False, command=self.size_changed, bg=CARD, troughcolor=ACCENT_SOFT,
            activebackground=ACCENT, sliderrelief="raised", borderwidth=1, highlightthickness=0,
        )
        scale.pack(side="left", fill="x", expand=True)
        self.size_label = label(size_row, f"{self.settings.size} px", 9, MUTED, width=7, anchor="e")
        self.size_label.pack(side="right", padx=(5, 0))

        toggles = tk.Frame(parent, bg=CARD)
        toggles.pack(fill="x", pady=(6, 11))
        for text, var in (("待机动画", self.floating_var), ("始终置顶", self.topmost_var), ("自动散步", self.stroll_var)):
            tk.Checkbutton(
                toggles, text=text, variable=var, command=self.change_options,
                bg=CARD, fg=INK, activebackground=CARD, activeforeground=INK, selectcolor=ACCENT_SOFT,
                font=(FONT, 10), borderwidth=0, highlightthickness=0, cursor="hand2",
            ).pack(side="left", padx=(0, 14))

        tools_row = tk.Frame(parent, bg=CARD)
        tools_row.pack(fill="x", pady=(0, 13))
        for title, action in (("收藏夹", self.tools.collection), ("桌宠便签", self.tools.memo), ("换装", self.tools.wardrobe)):
            button(tools_row, title, action).pack(side="left", padx=(0, 6))

        actions = tk.Frame(parent, bg=CARD)
        actions.pack(fill="x")
        self.show_button = button(actions, "放到桌面", self.show_pet, primary=True)
        self.show_button.pack(side="left", padx=(0, 8))
        self.hide_button = button(actions, "收回桌宠", self.hide_pet)
        self.hide_button.configure(state="disabled", disabledforeground="#8c839d")
        self.hide_button.pack(side="left")
        self.status = label(parent, "桌宠上桌后，可以拖动、点击和使用右键菜单。", 9, MUTED, anchor="w", justify="left", wraplength=335)
        self.status.pack(fill="x", pady=(7, 0))

    def build_focus(self, parent):
        title_row = tk.Frame(parent, bg=CARD)
        title_row.pack(fill="x")
        label(title_row, "陪我专注", 13, weight="bold").pack(side="left")
        self.summary = label(title_row, "", 9, MUTED)
        self.summary.pack(side="right")

        actions = tk.Frame(parent, bg=CARD)
        actions.pack(fill="x", pady=(7, 0))
        self.timer_label = label(actions, "", 21, ACCENT_HOVER, "bold", width=7, anchor="w")
        self.timer_label.pack(side="left", padx=(0, 6))
        self.minute_input = tk.Spinbox(
            actions, from_=1, to=180, width=4, textvariable=self.minutes_var,
            fg=INK, bg="#f8f6fc", buttonbackground=ACCENT_SOFT, relief="flat", justify="center",
            highlightthickness=1, highlightbackground=BORDER, font=(FONT, 10),
        )
        self.minute_input.pack(side="left", ipady=4)
        label(actions, "分钟", 10, MUTED).pack(side="left", padx=(5, 12))
        self.focus_button = button(actions, "开始专注", self.toggle_focus, primary=True)
        self.focus_button.pack(side="left", padx=(0, 7))
        button(actions, "陪伴手账", self.tools.history).pack(side="left")
        self.minutes_var.trace_add("write", self.minutes_changed)

    def choose_image(self):
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="选择桌宠图片",
            filetypes=[("图片 (JPG、JPEG、PNG、GIF)", ("*.jpg", "*.jpeg", "*.png", "*.gif"))],
        )
        if not selected:
            return
        try:
            media = read_pet_media(selected)
            self.profile.save_image(media.first, media.gif)
        except (ValueError, OSError) as error:
            messagebox.showerror("无法导入图片", str(error), parent=self.root)
            return
        self.media = media
        self.settings.pet_id = ""
        self.settings.custom_image = True
        self.settings.gif = media.gif is not None
        self.tools.close_wardrobe()
        self.update_character()

    def change_cutout(self):
        self.settings.remove_background = self.cutout_var.get()
        self.update_character()

    def update_character(self):
        self.image = self.image_for_display()
        self.refresh_preview()
        self.update_pet()
        self.persist()

    def use_example(self):
        self.settings.custom_image = False
        self.settings.gif = False
        self.settings.pet_id = ""
        self.media = read_pet_media(ASSETS / "tuantuan.png")
        self.tools.close_wardrobe()
        self.update_character()
        self.status.configure(text="已恢复内置示例。")

    def draw_preview(self):
        width = self.preview.winfo_width()
        height = self.preview.winfo_height()
        if min(width, height) < 4:
            return
        available = int((min(width, height) - 12) / MOTION_FRAME_RATIO)
        size = max(1, min(round(self.settings.size * 1.14), available))
        if size != self.preview_size:
            self.preview_motion = self.animation(size)
            self.preview_photos = {}
            self.preview_frame_id = None
            self.preview_size = size
        now = time.monotonic()
        idle = self.settings.floating and not self.clock.running
        frame = current_frame(self.preview_motion, now, self.preview_start, self.preview_idle, idle)
        frame_id = id(frame)
        if frame_id != self.preview_frame_id:
            photo = frame_photo(self.preview_photos, frame, self.root)
            self.preview.itemconfigure(self.preview_item, image=photo)
            self.preview_frame_id = frame_id
        center_x, center_y = width / 2, height / 2
        radius = max(26, min(width, height) * .36)
        self.preview.coords(
            self.preview_ring,
            center_x - radius, center_y - radius, center_x + radius, center_y + radius,
        )
        self.preview.coords(self.preview_item, center_x, center_y)

    def refresh_preview(self):
        self.preview_size = None
        self.preview_start = None
        self.preview_idle = time.monotonic()
        if not self.settings.custom_image:
            source = "内置示例 · 团团"
        elif self.media.gif is not None:
            source = f"GIF 动图 · {len(self.media.frames)} 帧"
            if self.settings.remove_background:
                if self.image is not self.media.first:
                    source += " · 已处理背景"
                elif self.image.getchannel("A").getextrema()[0] == 255:
                    source += " · 未识别均匀背景"
        elif self.image is not self.media.first:
            source = "自定义图片 · 纯色背景已抠除"
        elif self.media.first.getchannel("A").getextrema()[0] < 255:
            source = "自定义图片 · 透明背景"
        elif self.settings.remove_background:
            source = "自定义图片 · 边缘底色未能分离"
        else:
            source = "自定义图片 · 显示原背景"
        self.image_label.configure(text=source)
        self.draw_preview()

    def preview_response(self, _event=None):
        self.preview_start = time.monotonic()

    def animate_preview(self):
        if self.preview.winfo_ismapped():
            self.draw_preview()
        delay = 20 if self.media.gif is not None else FRAME_INTERVAL_MS
        self.preview_job = self.root.after(delay, self.animate_preview)

    def name_changed(self, *_):
        if self.loading:
            return
        self.settings.name = self.name_var.get().strip()[:20] or "团团"
        self.pet_name.configure(text=self.settings.name)
        self.schedule_save()

    def size_changed(self, value):
        if self.loading:
            return
        self.settings.size = round(float(value))
        self.size_label.configure(text=f"{self.settings.size} px")
        self.refresh_preview()
        self.update_pet()
        self.schedule_save()

    def change_options(self):
        self.settings.topmost = self.topmost_var.get()
        self.settings.floating = self.floating_var.get()
        self.settings.stroll = self.stroll_var.get()
        if self.pet is not None:
            self.pet.window.attributes("-topmost", self.settings.topmost)
            self.pet.reset_walk()
            if self.settings.topmost:
                self.pet.window.lift()
        self.tools.sync_memo()
        self.persist()

    def update_pet(self):
        if self.pet is not None:
            self.pet.update_appearance()
            self.settings.x, self.settings.y = self.pet.x, self.pet.y

    def restore_pets(self):
        self.restore_job = None
        if self.settings.visible:
            self.show_pet()
        if self.desk.second_pet_id:
            self.show_second(self.desk.second_pet_id, ensure_main=False)

    def show_pet(self):
        if self.pet is None:
            self.pet = DesktopPet(self)
            self.pet.place_beside(self.second)
            self.pet.show()
        elif self.settings.topmost:
            self.pet.window.lift()
        self.settings.visible = True
        self.settings.x, self.settings.y = self.pet.x, self.pet.y
        self.hide_button.configure(state="normal")
        self.show_button.configure(text="桌宠已上桌", state="disabled", disabledforeground="white")
        self.status.configure(text="点一下让角色回应，按住可以拖动，右键打开菜单。")
        self.tools.sync_memo()
        self.persist()

    def hide_pet(self):
        if self.pet is not None:
            self.settings.x, self.settings.y = self.pet.x, self.pet.y
            self.pet.destroy()
            self.pet = None
        self.settings.visible = False
        self.hide_button.configure(state="disabled")
        self.show_button.configure(text="放到桌面", state="normal")
        self.status.configure(text="桌宠已收回，下次上桌会回到保存的位置。")
        self.tools.sync_memo()
        self.persist()

    def remember_position(self, pet=None):
        pet = self.pet if pet is None else pet
        if pet is None:
            return
        pet.settings.x, pet.settings.y = pet.x, pet.y
        if pet.is_second:
            try:
                self.desk.remember_pet(pet.settings)
            except OSError:
                self.status.configure(text="第二只桌宠的位置未能保存，请检查数据目录。")
        else:
            self.persist()

    def show_second(self, key, *, ensure_main=True):
        if key == self.settings.pet_id:
            self.status.configure(text="这只已经是主桌宠，请选择另一只。")
            return False
        if key not in self.desk.companions:
            self.status.configure(text="请先从收藏夹选择一只桌宠。")
            return False
        if self.second is not None and self.second.settings.pet_id == key:
            if ensure_main and self.pet is None:
                self.show_pet()
            self.status.configure(text=f"「{self.second.settings.name}」已经在桌面上。")
            return True
        try:
            settings, media = self.desk.load_media(key)
        except (ValueError, OSError) as error:
            self.status.configure(text=f"第二只桌宠加载失败。{error}")
            return False

        second = DesktopPet(self, companion=(settings, media))
        try:
            if self.desk.second_pet_id != key:
                self.desk.set_second_pet(key)
        except OSError:
            second.destroy()
            self.status.configure(text="第二只桌宠未能保存，请检查数据目录。")
            return False
        if ensure_main and self.pet is None:
            self.show_pet()
        if self.second is not None:
            self.remember_position(self.second)
            self.second.destroy()
        self.second = second
        self.second.place_beside(self.pet)
        self.second.show()
        self.remember_position(self.second)
        self.status.configure(text=f"「{settings.name}」已作为第二只上桌。右键可单独收回。")
        return True

    def hide_second(self):
        try:
            self.desk.set_second_pet("")
        except OSError:
            self.status.configure(text="第二只桌宠的显示状态未能保存，请检查数据目录。")
            return False
        if self.second is not None:
            self.remember_position(self.second)
            self.second.destroy()
            self.second = None
        self.status.configure(text="第二只桌宠已收回。")
        return True

    def favorite_pet(self):
        try:
            self.settings.pet_id = self.desk.favorite(self.settings, self.media.first, self.media.gif)
        except OSError as error:
            messagebox.showerror("收藏失败", str(error), parent=self.root)
            return ""
        self.persist()
        self.status.configure(text=f"已收藏「{self.settings.name}」。")
        return self.settings.pet_id

    def delete_companion(self, key):
        active_main = self.settings.pet_id == key
        if active_main and self.settings.custom_image:
            self.profile.save_image(self.media.first, self.media.gif)
        image_removed = self.desk.delete_companion(key)
        if active_main:
            self.settings.pet_id = ""
            self.persist()
        if self.second is not None and self.second.settings.pet_id == key:
            self.second.destroy()
            self.second = None
        return image_removed

    def activate_companion(self, key):
        from_second = self.second is not None and self.second.settings.pet_id == key
        if from_second:
            self.remember_position(self.second)
        try:
            settings, media = self.desk.load_media(key)
        except (ValueError, OSError) as error:
            messagebox.showerror("无法加载桌宠", str(error), parent=self.root)
            return False
        if from_second and not self.hide_second():
            return False
        self.persist()
        settings.minutes = self.settings.minutes
        settings.visible = self.pet is not None or from_second
        self.settings = settings
        self.media = media
        self.loading = True
        try:
            self.name_var.set(settings.name)
            self.size_var.set(settings.size)
            self.cutout_var.set(settings.remove_background)
            self.topmost_var.set(settings.topmost)
            self.floating_var.set(settings.floating)
            self.stroll_var.set(settings.stroll)
        finally:
            self.loading = False
        self.pet_name.configure(text=settings.name)
        self.size_label.configure(text=f"{settings.size} px")
        if self.pet is not None:
            self.pet.settings = settings
            self.pet.reset_walk()
        self.tools.close_wardrobe()
        self.update_character()
        if settings.visible and self.pet is None:
            self.show_pet()
        self.status.configure(text=f"已切换到「{settings.name}」。")
        return True

    def apply_outfit(self, items, follow=None):
        self.settings.outfit = normalize_outfit(items)
        self.settings.accessory = ""
        if follow is not None:
            self.settings.follow_gif = follow
        self.refresh_preview()
        self.update_pet()
        self.persist()
        self.status.configure(text=f"已应用搭配，共 {len(self.settings.outfit)} 件配件。")

    def show_settings(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_set()

    def minutes_changed(self, *_):
        try:
            value = int(self.minutes_var.get())
        except ValueError:
            return
        if 1 <= value <= 180:
            self.settings.minutes = value
            if not self.clock.running:
                self.update_timer()
            self.schedule_save()

    def toggle_focus(self):
        if self.clock.running:
            self.finish_focus()
        else:
            try:
                minutes = int(self.minutes_var.get())
                if not 1 <= minutes <= 180:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("检查专注时长", "请输入 1～180 之间的整分钟。", parent=self.root)
                return
            self.settings.minutes = minutes
            self.clock.start(minutes * 60)
            self.refresh_focus()
            self.persist()

    def finish_focus(self):
        record = self.clock.finish()
        if record is not None:
            self.history.append(record)
            self.persist()
            self.refresh_focus()
            if self.tools.refresh_journal is not None:
                self.tools.refresh_journal()
            self.status.configure(text=f"已记录本次专注 · {format_duration(record.seconds)}")

    def update_timer(self):
        total = self.clock.remaining() if self.clock.running else self.settings.minutes * 60
        minutes, seconds = divmod(total, 60)
        self.timer_label.configure(text=f"{minutes:02d}:{seconds:02d}")

    def refresh_focus(self):
        self.update_timer()
        running = self.clock.running
        self.focus_button.configure(text="结束并保存" if running else "开始专注")
        self.minute_input.configure(state="disabled" if running else "normal")
        count, seconds = today_summary(self.history, datetime.now().date())
        self.summary.configure(text=f"今天 {count} 次 · {format_duration(seconds)}")

    def tick(self):
        if self.clock.running:
            if self.clock.remaining() == 0:
                self.finish_focus()
            else:
                self.update_timer()
        self.focus_job = self.root.after(250, self.tick)

    def schedule_save(self):
        if self.save_job is not None:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(350, self.save_scheduled)

    def save_scheduled(self):
        self.save_job = None
        self.persist()

    def persist(self):
        try:
            self.profile.write(self.settings, self.history)
            self.desk.remember_pet(self.settings)
        except OSError:
            self.status.configure(text="设置写入失败，请检查数据目录的写入权限。")

    def close(self):
        for job in (self.preview_job, self.focus_job, self.restore_job, self.save_job):
            if job is not None:
                self.root.after_cancel(job)
        if self.tools.save_journal is not None:
            self.tools.save_journal()
        if self.clock.running:
            self.finish_focus()
        if self.pet is not None:
            self.settings.x, self.settings.y = self.pet.x, self.pet.y
            self.pet.destroy()
        if self.second is not None:
            self.remember_position(self.second)
            self.second.destroy()
        self.persist()
        self.root.destroy()


def main():
    default_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "DeskPetStudio"
    parser = argparse.ArgumentParser(description="启动 Windows 桌宠工坊")
    parser.add_argument("--data-dir", type=Path, default=default_data, help="设置与专注记录所在目录")
    arguments = parser.parse_args()
    root = tk.Tk()
    Studio(root, arguments.data_dir)
    root.mainloop()


if __name__ == "__main__":
    main()
