"""桌宠收藏夹、便签、手账和换装面板。"""

import calendar
from datetime import date, datetime
import tkinter as tk
from tkinter import messagebox, ttk

from pet_core import current_outfit
from pet_data import adjacent_month, sessions_by_day
from pet_outfits import ACCESSORIES
from pet_wardrobe import Wardrobe

FONT = "Microsoft YaHei UI"
BG = "#f3f1fa"
INK = "#29223e"
MUTED = "#5e5673"
ACCENT = "#6544a3"


class PetWindows:
    def __init__(self, studio):
        self.studio = studio
        self.data = studio.desk
        self.windows = {}
        self.memo_popover = None

    def open(self, title, size):
        existing = self.windows.get(title)
        if existing is not None and existing.winfo_exists():
            existing.deiconify()
            existing.lift()
            return None
        window = tk.Toplevel(self.studio.root)
        self.windows[title] = window
        window.title(title)
        window.geometry(size)
        window.configure(bg=BG)
        body = ttk.Frame(window, padding=15)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=title, font=(FONT, 15, "bold"), foreground=INK).pack(anchor="w", pady=(0, 9))
        return window, body

    def collection(self):
        panel = self.open("桌宠收藏夹", "650x380")
        if panel is None:
            return
        window, body = panel
        ttk.Label(body, text="双击切换主桌宠，或选另一只作为第二只上桌。", foreground=MUTED).pack(anchor="w", pady=(0, 7))
        tree = ttk.Treeview(body, columns=("name", "size", "accessory"), show="headings", height=8, selectmode="browse")
        for key, title, width in (("name", "名字", 225), ("size", "大小", 105), ("accessory", "配件", 105)):
            tree.heading(key, text=title)
            tree.column(key, width=width, anchor="w")
        tree.pack(fill="both", expand=True)
        status = ttk.Label(body, foreground=MUTED)

        def refresh(selected=""):
            for item in tree.get_children():
                tree.delete(item)
            for key, settings in self.data.companions.items():
                outfit = current_outfit(settings)
                summary = "无配件" if not outfit else "、".join(ACCESSORIES[item["kind"]] for item in outfit)
                tree.insert("", "end", iid=key, values=(settings.name, f"{settings.size} px", summary))
            keys = tree.get_children()
            if keys:
                tree.selection_set(selected if selected in keys else keys[0])
            shown = f"第二只 · {self.studio.second.settings.name}" if self.studio.second else "第二只未上桌"
            status.configure(text=f"已收藏 {len(keys)} 只桌宠   ·   {shown}")
            remove_second.configure(state="normal" if self.studio.second else "disabled")
            update_delete_state()

        def update_delete_state(_event=None):
            delete_button.configure(state="normal" if tree.selection() else "disabled")

        def add():
            key = self.studio.favorite_pet()
            if key:
                refresh(key)

        def activate(_event=None):
            selected = tree.selection()
            if selected and self.studio.activate_companion(selected[0]):
                refresh(selected[0])

        def bring_second():
            selected = tree.selection()
            if selected:
                if self.studio.show_second(selected[0]):
                    refresh(selected[0])
                else:
                    status.configure(text=self.studio.status.cget("text"))

        def recall_second():
            selected = tree.selection()
            if self.studio.hide_second():
                refresh(selected[0] if selected else "")

        def delete():
            selected = tree.selection()
            if not selected:
                return
            key = selected[0]
            name = self.data.companions[key].name
            message = f"删除「{name}」的收藏？"
            if self.data.second_pet_id == key:
                message += "\n这只桌宠也会从桌面收回。"
            if not messagebox.askyesno("删除收藏", message, icon="warning", default="no", parent=window):
                return
            try:
                image_removed = self.studio.delete_companion(key)
            except OSError as error:
                messagebox.showerror("删除收藏失败", str(error), parent=window)
                return
            refresh()
            if not image_removed:
                status.configure(text="已删除收藏，图片副本暂未清理。")

        def on_focus(event):
            if event.widget is window:
                selected = tree.selection()
                refresh(selected[0] if selected else "")

        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(9, 4))
        ttk.Button(actions, text="收藏当前", command=add).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="切换到所选", command=activate).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="作为第二只上桌", command=bring_second).pack(side="left", padx=(0, 6))
        remove_second = ttk.Button(actions, text="收回第二只", command=recall_second)
        remove_second.pack(side="left")
        delete_button = ttk.Button(actions, text="删除收藏", command=delete)
        delete_button.pack(side="right", padx=(6, 0))
        status.pack(anchor="w")
        tree.bind("<Double-1>", activate)
        tree.bind("<<TreeviewSelect>>", update_delete_state)
        window.bind("<FocusIn>", on_focus)
        refresh(self.studio.settings.pet_id)

    def memo(self):
        panel = self.open("桌宠便签", "540x390")
        if panel is None:
            return
        window, body = panel
        source = tk.StringVar()
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(0, 8))
        entry = ttk.Entry(row, textvariable=source)
        entry.pack(side="left", fill="x", expand=True)
        status = ttk.Label(body, foreground=MUTED)
        tree = ttk.Treeview(body, columns=("memo", "status"), show="headings", height=8, selectmode="browse")
        tree.heading("memo", text="便签")
        tree.heading("status", text="状态")
        tree.column("memo", width=345)
        tree.column("status", width=110, stretch=False)

        def refresh(selected=""):
            for item in tree.get_children():
                tree.delete(item)
            for key, memo in reversed(tuple(self.data.notes.items())):
                state = "已完成" if memo.done else "已贴出" if self.data.pinned == key else "待完成"
                tree.insert("", "end", iid=key, values=(memo.text, state))
            keys = tree.get_children()
            if keys:
                tree.selection_set(selected if selected in keys else keys[0])
            update_delete_state()
            self.sync_memo()

        def update_delete_state(_event=None):
            delete_button.configure(state="normal" if tree.selection() else "disabled")

        def add(_event=None):
            text = source.get().strip()
            if not text:
                status.configure(text="先写一条便签。")
                return
            if len(text) > 120:
                status.configure(text="一条便签最多写 120 字。")
                return
            key = self.data.add_memo(text)
            source.set("")
            status.configure(text="已保存，桌宠在桌面时会显示这条便签。")
            refresh(key)

        def finish():
            selected = tree.selection()
            if selected:
                self.data.complete_memo(selected[0])
                status.configure(text="便签已标为完成。")
                refresh(selected[0])

        def pin():
            selected = tree.selection()
            if selected and not self.data.notes[selected[0]].done:
                self.data.pin_memo(selected[0])
                refresh(selected[0])

        def unpin():
            self.data.pin_memo("")
            refresh()

        def delete():
            selected = tree.selection()
            if not selected or not messagebox.askyesno(
                "删除便签", "删除所选便签？", icon="warning", default="no", parent=window,
            ):
                return
            try:
                self.data.delete_memo(selected[0])
            except OSError as error:
                messagebox.showerror("删除便签失败", str(error), parent=window)
                return
            status.configure(text="便签已删除。")
            refresh()

        ttk.Button(row, text="添加便签", command=add).pack(side="left", padx=(7, 0))
        tree.pack(fill="both", expand=True)
        actions = ttk.Frame(body)
        actions.pack(fill="x", pady=(8, 5))
        for title, action in (("贴在桌宠边", pin), ("标为完成", finish), ("收起便签", unpin)):
            ttk.Button(actions, text=title, command=action).pack(side="left", padx=(0, 5))
        delete_button = ttk.Button(actions, text="删除便签", command=delete)
        delete_button.pack(side="right")
        status.pack(anchor="w")
        entry.bind("<Return>", add)
        tree.bind("<<TreeviewSelect>>", update_delete_state)
        refresh()
        entry.focus_set()

    def sync_memo(self):
        pet = self.studio.pet
        note = self.data.notes.get(self.data.pinned)
        if pet is None or note is None or note.done:
            if self.memo_popover is not None:
                self.memo_popover.withdraw()
            return
        if self.memo_popover is None:
            popup = tk.Toplevel(self.studio.root)
            self.memo_popover = popup
            popup.withdraw()
            popup.overrideredirect(True)
            self.bubble_text = tk.Label(
                popup, bg="#fff2d9", fg="#5b432c", font=(FONT, 10), padx=10, pady=8,
                justify="left", anchor="w", wraplength=180, highlightbackground="#e3c798",
                highlightthickness=1, cursor="hand2",
            )
            self.bubble_text.pack()
            self.bubble_text.bind("<Button-1>", lambda _event: self.memo())
        if self.bubble_text.cget("text") != note.text:
            self.bubble_text.configure(text=note.text)
            self.bubble_text.update_idletasks()
        window = self.memo_popover
        window.attributes("-topmost", pet.settings.topmost)
        width, height = self.bubble_text.winfo_reqwidth(), self.bubble_text.winfo_reqheight()
        x = pet.x + pet.width + 4
        if x + width > pet.window.winfo_screenwidth():
            x = pet.x - width - 4
        y = max(0, min(pet.y + max(0, pet.height // 4), pet.window.winfo_screenheight() - height - 48))
        window.geometry(f"{width}x{height}+{max(0, x)}+{y}")
        if window.state() == "withdrawn":
            window.deiconify()

    def history(self):
        panel = self.open("陪伴手账", "765x475")
        if panel is None:
            return
        window, body = panel
        row = ttk.Frame(body)
        row.pack(fill="both", expand=True)
        calendar_panel = ttk.Frame(row)
        calendar_panel.pack(side="left", fill="y", padx=(0, 14))
        detail = ttk.Frame(row)
        detail.pack(side="left", fill="both", expand=True)
        nav = ttk.Frame(calendar_panel)
        nav.pack(fill="x", pady=(0, 7))
        month_text = ttk.Label(nav, font=(FONT, 11, "bold"), anchor="center")
        months = ttk.Frame(calendar_panel)
        months.pack()
        title = ttk.Label(detail, font=(FONT, 11, "bold"))
        title.pack(anchor="w")
        list_box = tk.Listbox(detail, height=7, bg="white", fg=INK, borderwidth=1)
        list_box.pack(fill="x", pady=(5, 10))
        ttk.Label(detail, text="每日小结").pack(anchor="w")
        reflection = tk.Text(detail, height=4, wrap="word", font=(FONT, 10), undo=True, padx=6, pady=4)
        reflection.pack(fill="both", expand=True, pady=(5, 6))
        saved_label = ttk.Label(detail, foreground=MUTED)
        selected = date.today()
        month = selected.replace(day=1)

        def save():
            self.data.save_reflection(selected, reflection.get("1.0", "end-1c"))

        def select(day):
            nonlocal selected, month
            save()
            selected = day
            month = day.replace(day=1)
            render()

        def turn(offset):
            select(adjacent_month(month, offset))

        def load_detail():
            records = sessions_by_day(self.studio.history).get(selected, [])
            seconds = sum(record.seconds for record in records)
            title.configure(text=f"{selected:%Y-%m-%d} · {len(records)} 次 · {seconds // 60} 分 {seconds % 60} 秒")
            list_box.delete(0, "end")
            for record in reversed(records):
                when = datetime.fromisoformat(record.started_at)
                result = "计时完成" if record.completed else "提前结束"
                list_box.insert("end", f"{when:%H:%M}    {record.seconds // 60} 分 {record.seconds % 60} 秒    {result}")
            if not records:
                list_box.insert("end", "这一天还没有专注记录")

        def render():
            month_text.configure(text=f"{month.year} 年 {month.month} 月")
            for child in months.winfo_children():
                child.destroy()
            for index, weekday in enumerate("一二三四五六日"):
                ttk.Label(months, width=5, text=weekday, anchor="center").grid(row=0, column=index, pady=3)
            days = sessions_by_day(self.studio.history)
            for row_index, week in enumerate(calendar.Calendar().monthdayscalendar(month.year, month.month), 1):
                for column, number in enumerate(week):
                    if not number:
                        continue
                    day = month.replace(day=number)
                    marked = day in days or day.isoformat() in self.data.journal
                    control = tk.Button(
                        months, text=f"{number}{' ·' if marked else ''}", width=4, height=2,
                        bg=ACCENT if day == selected else "white", fg="white" if day == selected else INK,
                        relief="flat", command=lambda pick=day: select(pick),
                    )
                    control.grid(row=row_index, column=column, padx=1, pady=1)
            load_detail()
            reflection.delete("1.0", "end")
            reflection.insert("1.0", self.data.journal.get(selected.isoformat(), ""))
            saved_label.configure(text="")

        def save_button():
            save()
            render()
            saved_label.configure(text="小结已保存")

        def refresh_after_focus():
            save()
            render()

        def close():
            save()
            self.refresh_journal = None
            self.save_journal = None
            window.destroy()

        ttk.Button(nav, text="上月", width=5, command=lambda: turn(-1)).pack(side="left")
        month_text.pack(side="left", expand=True, fill="x")
        ttk.Button(nav, text="下月", width=5, command=lambda: turn(1)).pack(side="right")
        ttk.Button(calendar_panel, text="回到今天", command=lambda: select(date.today())).pack(anchor="w", pady=(10, 3))
        ttk.Label(calendar_panel, text="带点的日期有专注记录或小结。", foreground=MUTED).pack(anchor="w")
        ttk.Button(detail, text="保存小结", command=save_button).pack(side="left")
        saved_label.pack(side="left", padx=8)
        window.protocol("WM_DELETE_WINDOW", close)
        self.refresh_journal = refresh_after_focus
        self.save_journal = save
        render()

    refresh_journal = None
    save_journal = None

    def close_wardrobe(self):
        wardrobe = self.windows.get("桌宠换装")
        if wardrobe is not None and wardrobe.winfo_exists():
            wardrobe.destroy()

    def wardrobe(self):
        panel = self.open("桌宠换装", "760x500")
        if panel is None:
            return None
        window, body = panel
        window.minsize(660, 445)
        return Wardrobe(window, body, self.studio)
