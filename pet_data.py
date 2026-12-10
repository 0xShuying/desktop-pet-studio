"""收藏、便签和日期小结的本地存储。"""

import json
import re
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

from pet_core import read_pet_media, settings_from_dict, write_atomic, write_png
from pet_outfits import normalize_outfit


@dataclass
class Memo:
    text: str
    done: bool = False


class DeskData:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.path = self.folder / "desk-tools.json"
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, UnicodeError, json.JSONDecodeError):
            saved = {}
        if not isinstance(saved, dict):
            saved = {}

        companions = saved.get("companions")
        self.companions = {}
        if isinstance(companions, dict):
            for key, value in companions.items():
                if re.fullmatch(r"[a-f0-9]{32}", key) and isinstance(value, dict):
                    self.companions[key] = replace(settings_from_dict(value), pet_id=key)
        second_pet = saved.get("second_pet_id", "")
        self.second_pet_id = second_pet if isinstance(second_pet, str) and second_pet in self.companions else ""

        notes = saved.get("notes")
        self.notes = {}
        if isinstance(notes, dict):
            for key, value in notes.items():
                if isinstance(value, dict) and isinstance(value.get("text"), str):
                    self.notes[key] = Memo(value["text"], value.get("done") is True)
        self.pinned = saved.get("pinned", "")
        if not isinstance(self.pinned, str) or self.pinned not in self.notes:
            self.pinned = ""

        journal = saved.get("journal")
        self.journal = {key: value for key, value in journal.items() if isinstance(value, str)} if isinstance(journal, dict) else {}
        outfits = saved.get("outfits")
        self.outfits = {
            name[:30]: normalize_outfit(items)
            for name, items in outfits.items() if name.strip() and isinstance(items, list)
        } if isinstance(outfits, dict) else {}

    def write(self):
        payload = {
            "companions": {key: asdict(settings) for key, settings in self.companions.items()},
            "second_pet_id": self.second_pet_id,
            "notes": {key: asdict(note) for key, note in self.notes.items()},
            "pinned": self.pinned,
            "journal": self.journal,
            "outfits": self.outfits,
        }
        write_atomic(self.path, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))

    def favorite(self, settings, image, gif=None):
        key = settings.pet_id if settings.pet_id in self.companions else uuid4().hex
        if key not in self.companions:
            path = self.image_path(key, gif is not None)
            if gif is None:
                write_png(path, image)
            else:
                write_atomic(path, gif)
        self.companions[key] = replace(settings, pet_id=key, gif=gif is not None)
        self.write()
        return key

    def remember_pet(self, settings):
        key = settings.pet_id
        if key in self.companions and settings != self.companions[key]:
            previous = self.companions[key]
            self.companions[key] = replace(settings)
            try:
                self.write()
            except OSError:
                self.companions[key] = previous
                raise

    def set_second_pet(self, key):
        if key and key not in self.companions:
            raise ValueError("请从收藏夹选择第二只桌宠。")
        if key == self.second_pet_id:
            return
        previous = self.second_pet_id
        self.second_pet_id = key
        try:
            self.write()
        except OSError:
            self.second_pet_id = previous
            raise

    def image_path(self, key, gif=False):
        extension = ".gif" if gif else ".png"
        return self.folder / "companions" / f"{key}{extension}"

    def load_pet(self, key):
        settings, media = self.load_media(key)
        return settings, media.first

    def load_media(self, key):
        settings = replace(self.companions[key])
        return settings, read_pet_media(self.image_path(key, settings.gif))

    def delete_companion(self, key):
        """Remove the favorite and return whether its private image was cleaned up."""
        if key not in self.companions:
            return True
        previous = self.companions.copy()
        previous_second = self.second_pet_id
        settings = self.companions.pop(key)
        if self.second_pet_id == key:
            self.second_pet_id = ""
        try:
            self.write()
        except OSError:
            self.companions = previous
            self.second_pet_id = previous_second
            raise

        try:
            self.image_path(key, settings.gif).unlink(missing_ok=True)
        except OSError:
            return False
        return True

    def save_outfit(self, name, items):
        name = name.strip()
        if not 1 <= len(name) <= 30:
            raise ValueError("搭配名称需要有 1～30 个字符。")
        previous = self.outfits.copy()
        self.outfits[name] = normalize_outfit(items)
        try:
            self.write()
        except OSError:
            self.outfits = previous
            raise

    def add_memo(self, text):
        key = uuid4().hex
        self.notes[key] = Memo(text.strip())
        self.pinned = key
        self.write()
        return key

    def pin_memo(self, key):
        if key and self.notes[key].done:
            return
        self.pinned = key
        self.write()

    def complete_memo(self, key):
        self.notes[key].done = True
        if self.pinned == key:
            self.pinned = ""
        self.write()

    def delete_memo(self, key):
        if key not in self.notes:
            return
        previous = self.notes.copy()
        previous_pinned = self.pinned
        del self.notes[key]
        if self.pinned == key:
            self.pinned = ""
        try:
            self.write()
        except OSError:
            self.notes = previous
            self.pinned = previous_pinned
            raise

    def save_reflection(self, day, text):
        key = day.isoformat()
        text = text.strip()
        if text == self.journal.get(key, ""):
            return
        if text:
            self.journal[key] = text
        else:
            self.journal.pop(key, None)
        self.write()


def sessions_by_day(records):
    days = {}
    for record in records:
        day = datetime.fromisoformat(record.started_at).date()
        days.setdefault(day, []).append(record)
    return days


def adjacent_month(day, distance):
    year, zero_based_month = divmod(day.year * 12 + day.month - 1 + distance, 12)
    if not 1 <= year <= 9999:
        return day
    return date(year, zero_based_month + 1, 1)
