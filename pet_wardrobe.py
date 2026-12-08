"""可试戴、拖动和保存多件配件的换装窗口。"""

import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from PIL import ImageTk

from pet_core import GifAnimation, MOTION_FRAME_RATIO, current_outfit
from pet_outfits import (
    ACCESSORIES, ACCESSORY_ANCHORS, MAX_ACCESSORY_SCALE, MAX_LAYERS, MIN_ACCESSORY_SCALE,
    PRESETS, accessory_unit, layer, normalize_outfit,
)


class Wardrobe:
    def __init__(self, window, body, studio):
        self.window = window
        self.studio = studio
        self.draft = normalize_outfit(current_outfit(studio.settings))
        self.pose = None
        self.photo = None
        self.frame = None
        self.frame_number = 0
        self.sprite_box = None
        self.grab = None
        self.timer = None
        self.started = time.monotonic()
        self.status = tk.StringVar()
        self.playing = tk.BooleanVar(value=True)
        self.following = tk.BooleanVar(value=studio.settings.follow_gif)
        self.build(body)
        self.refresh_choices()
        self.refresh_pieces(0)
        self.timer = window.after(25, self.animate)
        window.bind("<Destroy>", self.close, add="+")

    def build(self, body):
        ttk.Label(body, text="试戴一套预设，或逐件添加配件。在左侧拖动，右侧调整大小。").pack(anchor="w")
        workspace = ttk.Frame(body)
        workspace.pack(fill="both", expand=True, pady=(10, 0))
        preview = ttk.Frame(workspace)
        preview.pack(side="left", fill="both", expand=True, padx=(0, 12))
        self.canvas = tk.Canvas(preview, bg="#eee7fa", width=315, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.item_id = self.canvas.create_image(0, 0, anchor="nw")
        for event, action in (
            ("<Configure>", self.redraw), ("<ButtonPress-1>", self.press),
            ("<B1-Motion>", self.move), ("<ButtonRelease-1>", self.release),
        ):
            self.canvas.bind(event, action)
        if self.studio.media.gif is not None:
            motion = ttk.Frame(preview)
            motion.pack(fill="x", pady=(5, 0))
            ttk.Checkbutton(motion, text="播放 GIF 预览", variable=self.playing, command=self.redraw).pack(side="left")
            ttk.Checkbutton(motion, text="配件跟随 GIF", variable=self.following, command=self.redraw).pack(side="left", padx=(6, 0))

        controls = ttk.Frame(workspace)
        controls.pack(side="right", fill="y")
        ttk.Label(controls, text="整套搭配", font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        self.choices = ttk.Combobox(controls, width=19, state="readonly")
        self.choices.pack(fill="x", pady=(5, 6))
        self.choices.bind("<<ComboboxSelected>>", self.try_outfit)
        ttk.Button(controls, text="试戴所选搭配", command=self.try_outfit).pack(fill="x", pady=(0, 10))

        ttk.Label(controls, text="添加配件", font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        add_row = ttk.Frame(controls)
        add_row.pack(fill="x", pady=(5, 6))
        self.kinds = {title: key for key, title in ACCESSORIES.items() if key}
        self.accessory = ttk.Combobox(add_row, values=list(self.kinds), state="readonly", width=13)
        self.accessory.current(0)
        self.accessory.pack(side="left", fill="x", expand=True)
        ttk.Button(add_row, text="添加", width=5, command=self.add).pack(side="right", padx=(5, 0))

        self.pieces = tk.Listbox(controls, height=5, exportselection=False, font=("Microsoft YaHei UI", 10))
        self.pieces.pack(fill="x")
        self.pieces.bind("<<ListboxSelect>>", self.select_piece)
        sizing = ttk.Frame(controls)
        sizing.pack(fill="x", pady=(6, 2))
        ttk.Label(sizing, text="配件大小").pack(side="left")
        self.percent = ttk.Label(sizing, text="100%")
        self.percent.pack(side="right")
        self.slider = tk.Scale(
            controls, from_=MIN_ACCESSORY_SCALE, to=MAX_ACCESSORY_SCALE, resolution=5,
            orient="horizontal", showvalue=False, command=self.resize_piece, highlightthickness=0,
        )
        self.slider.pack(fill="x")
        ttk.Button(controls, text="取下所选配件", command=self.remove).pack(fill="x", pady=(3, 0))

        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(10, 0))
        ttk.Button(actions, text="保存为搭配", command=self.save).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="应用到桌宠", command=self.apply).pack(side="left")
        ttk.Label(actions, textvariable=self.status).pack(side="left", padx=8)

    def refresh_choices(self):
        items = [f"预设 · {name}" for name in PRESETS]
        items.extend(f"我的 · {name}" for name in self.studio.desk.outfits)
        self.choices.configure(values=items)
        if not self.choices.get():
            self.choices.current(0)

    def selected(self):
        indices = self.pieces.curselection()
        return indices[0] if indices else None

    def refresh_pieces(self, index=None):
        self.pieces.delete(0, "end")
        for item in self.draft:
            self.pieces.insert("end", ACCESSORIES[item["kind"]])
        if index is not None and self.draft:
            self.pieces.selection_set(min(index, len(self.draft) - 1))
        self.select_piece()
        self.redraw()

    def try_outfit(self, _event=None):
        owner, _, name = self.choices.get().partition(" · ")
        lookup = PRESETS if owner == "预设" else self.studio.desk.outfits
        if name in lookup:
            self.draft = normalize_outfit(lookup[name])
            self.refresh_pieces(0)
            self.status.set(f"正在试戴「{name}」")

    def add(self):
        if len(self.draft) == MAX_LAYERS:
            self.status.set(f"一套搭配最多 {MAX_LAYERS} 件")
            return
        key = self.kinds[self.accessory.get()]
        self.draft.append(layer(key, *ACCESSORY_ANCHORS[key]))
        self.refresh_pieces(len(self.draft) - 1)

    def remove(self):
        index = self.selected()
        if index is not None:
            self.draft.pop(index)
            self.refresh_pieces(index)

    def select_piece(self, _event=None):
        index = self.selected()
        self.slider.configure(state="normal" if index is not None else "disabled")
        scale = self.draft[index]["scale"] if index is not None else 100
        if index is not None:
            self.slider.set(scale)
        self.percent.configure(text=f"{scale}%")

    def resize_piece(self, scale):
        index = self.selected()
        if index is not None:
            self.draft[index]["scale"] = round(float(scale))
            self.percent.configure(text=f"{self.draft[index]['scale']}%")
            self.redraw()

    def press(self, event):
        self.grab = None
        if self.sprite_box is None:
            return
        left, top, width, height = self.sprite_box
        shown = self.pose.outfit_at(self.frame_number) if isinstance(self.pose, GifAnimation) else self.draft
        for index in reversed(range(len(shown))):
            item = shown[index]
            dx = event.x - (left + width * item["x"] / 1000)
            dy = event.y - (top + height * item["y"] / 1000)
            unit = accessory_unit((width, height), item["scale"])
            if abs(dx) <= max(9, unit * 1.48) and abs(dy) <= max(9, unit * 1.4):
                self.pieces.selection_clear(0, "end")
                self.pieces.selection_set(index)
                self.select_piece()
                base = self.draft[index]
                self.grab = index, dx, dy, item["x"] - base["x"], item["y"] - base["y"], self.frame_number
                return

    def move(self, event):
        if self.grab is not None:
            index, dx, dy, shift_x, shift_y, _ = self.grab
            left, top, width, height = self.sprite_box
            item = self.draft[index]
            item["x"] = round(max(0, min(1000, (event.x - dx - left) * 1000 / width - shift_x)))
            item["y"] = round(max(0, min(1000, (event.y - dy - top) * 1000 / height - shift_y)))
            self.redraw()

    def release(self, _event):
        self.grab = None

    def redraw(self, _event=None):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if min(width, height) < 30:
            return
        size = max(1, int((min(width, height) - 12) / MOTION_FRAME_RATIO))
        self.pose = self.studio.animation(size, self.draft, follow=self.following.get())
        left, top = (width - self.pose.still.width) // 2, (height - self.pose.still.height) // 2
        self.sprite_box = left + self.pose.pad, top + self.pose.pad, self.pose.width, self.pose.height
        self.canvas.coords(self.item_id, left, top)
        self.show_frame()

    def show_frame(self):
        if self.pose is None:
            return
        self.frame_number = 0
        if isinstance(self.pose, GifAnimation) and self.playing.get():
            self.frame_number = self.grab[-1] if self.grab is not None else self.pose.index_at(time.monotonic() - self.started)
        frame = self.pose.frame_at(self.frame_number) if isinstance(self.pose, GifAnimation) else self.pose.still
        if frame is not self.frame:
            self.photo = ImageTk.PhotoImage(frame, master=self.canvas)
            self.canvas.itemconfigure(self.item_id, image=self.photo)
            self.frame = frame

    def animate(self):
        if self.canvas.winfo_ismapped():
            self.show_frame()
        self.timer = self.window.after(25, self.animate)

    def save(self):
        name = simpledialog.askstring("保存搭配", "给这套搭配起个名字（最多 30 字）", parent=self.window)
        if name is None:
            return
        name = name.strip()
        if name in self.studio.desk.outfits and not messagebox.askyesno("同名搭配", "替换已有的同名搭配吗？", parent=self.window):
            return
        try:
            self.studio.desk.save_outfit(name, self.draft)
        except (ValueError, OSError) as error:
            messagebox.showerror("保存失败", str(error), parent=self.window)
            return
        self.refresh_choices()
        self.choices.set(f"我的 · {name}")
        self.status.set(f"已保存「{name}」")

    def apply(self):
        self.studio.apply_outfit(self.draft, follow=self.following.get())
        self.status.set("已应用到桌宠")

    def close(self, event):
        if event.widget is self.window and self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
