import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageDraw

from app import ASSETS, transparent_sprite
from pet_core import (
    RESPONSE_SECONDS, FocusClock, FocusRecord, GifAnimation, PetAnimation, PetMedia, Profile, Settings,
    current_outfit, fit_pet, passed_drag_threshold, read_pet_image, read_pet_media,
    remove_plain_background, settings_from_dict,
    today_summary, walk_step,
)
from pet_data import DeskData, adjacent_month, sessions_by_day
from pet_outfits import PRESETS, layer, normalize_outfit


class ImageTests(unittest.TestCase):
    def test_included_pet_contains_transparency(self):
        image = read_pet_image(ASSETS / "tuantuan.png")
        self.assertEqual(image.getchannel("A").getextrema(), (0, 255))

    def test_crop_and_resize_keep_alpha_and_proportions(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "pet.png"
            image = Image.new("RGBA", (40, 40))
            image.paste((50, 120, 210, 255), (10, 10, 30, 20))
            image.putpixel((10, 10), (50, 120, 210, 0))
            image.save(path)
            cropped = read_pet_image(path)
            resized = fit_pet(cropped, 100)
        self.assertEqual(cropped.size, (20, 10))
        self.assertEqual(resized.size, (100, 50))
        self.assertEqual(resized.getchannel("A").getextrema(), (0, 255))

    def test_jpg_and_jpeg_import_keep_background_and_restore_from_profile(self):
        with TemporaryDirectory() as temp:
            profile = Profile(temp)
            for extension in ("jpg", "jpeg"):
                with self.subTest(extension=extension):
                    path = Path(temp) / f"pet.{extension}"
                    original = Image.new("RGB", (20, 12), "white")
                    original.paste((180, 120, 45), (6, 3, 14, 9))
                    original.save(path)
                    image = read_pet_image(path)
                    self.assertEqual(image.size, (20, 12))
                    self.assertEqual(image.getchannel("A").getextrema(), (255, 255))
                    with Image.open(path) as decoded:
                        self.assertEqual(image.getpixel((0, 0))[:3], decoded.getpixel((0, 0)))
                    profile.save_image(image)
                    self.assertEqual(read_pet_image(profile.image_path).tobytes(), image.tobytes())

    def test_jpg_honors_exif_orientation(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "portrait.jpg"
            original = Image.new("RGB", (20, 12), "white")
            exif = original.getexif()
            exif[274] = 6  # EXIF Orientation: rotate 90 degrees clockwise.
            original.save(path, exif=exif)
            self.assertEqual(read_pet_image(path).size, (12, 20))

    def test_bad_png_and_fully_transparent_png_are_rejected(self):
        with TemporaryDirectory() as temp:
            bad = Path(temp) / "bad.png"
            bad.write_bytes(b"bad image")
            empty = Path(temp) / "blank.png"
            Image.new("RGBA", (20, 20)).save(empty)
            with self.assertRaisesRegex(ValueError, "有效"):
                read_pet_image(bad)
            with self.assertRaisesRegex(ValueError, "完全透明"):
                read_pet_image(empty)

    def test_transparent_color_does_not_erase_a_matching_pet_pixel(self):
        image = Image.new("RGBA", (2, 1))
        image.putpixel((0, 0), (255, 0, 255, 255))
        result, key = transparent_sprite(image)
        self.assertNotEqual(key, "#ff00ff")
        self.assertEqual(result.getpixel((0, 0)), (255, 0, 255))
        self.assertEqual(result.getpixel((1, 0)), tuple(bytes.fromhex(key[1:])))

    def test_later_gif_frame_can_use_the_overlay_color_key_in_visible_art(self):
        image = Image.new("RGBA", (2, 1))
        image.putpixel((0, 0), (255, 0, 255, 255))
        result, key = transparent_sprite(image, "#ff00ff")
        self.assertEqual(key, "#ff00ff")
        self.assertNotEqual(result.getpixel((0, 0)), (255, 0, 255))
        self.assertEqual(result.getpixel((1, 0)), (255, 0, 255))

    def test_cutout_removes_outer_white_but_keeps_enclosed_white_and_source(self):
        source = Image.new("RGBA", (100, 100), "white")
        draw = ImageDraw.Draw(source)
        draw.ellipse((20, 20, 79, 79), fill="white", outline="#6b4037", width=8)
        draw.point((8, 92), fill="#6b4037")
        before = source.tobytes()
        result = remove_plain_background(source)
        self.assertEqual(result.size, (60, 60))
        self.assertEqual(result.getpixel((0, 0))[3], 0)
        self.assertEqual(result.getpixel((30, 30)), (255, 255, 255, 255))
        self.assertEqual(source.tobytes(), before)

    def test_cutout_preserves_existing_alpha_and_returns_original_for_no_subject(self):
        transparent = Image.new("RGBA", (20, 20))
        solid = Image.new("RGBA", (20, 20), "white")
        self.assertIs(remove_plain_background(transparent), transparent)
        self.assertIs(remove_plain_background(solid), solid)


class MotionTests(unittest.TestCase):
    def test_click_and_drag_threshold(self):
        self.assertFalse(passed_drag_threshold(3, 4))
        self.assertTrue(passed_drag_threshold(-6, 0))
        self.assertTrue(passed_drag_threshold(4, 5))

    def test_animation_deforms_the_character_in_a_fixed_canvas(self):
        image = Image.new("RGBA", (60, 80))
        draw = ImageDraw.Draw(image)
        draw.rectangle((10, 2, 49, 74), fill="#aa8040")
        draw.rectangle((20, 15, 39, 60), fill="#eeeeee")
        motion = PetAnimation(image, 144)
        idle = motion.frame(.62)
        response = motion.frame(.44, response=True)
        self.assertEqual(idle.size, motion.still.size)
        self.assertEqual(response.size, motion.still.size)
        self.assertNotEqual(idle.tobytes(), motion.still.tobytes())
        self.assertNotEqual(response.tobytes(), idle.tobytes())
        self.assertIs(motion.frame(RESPONSE_SECONDS, response=True), motion.still)
        self.assertIs(motion.frame(.44, response=True), response)

    def test_old_profiles_keep_animation_preference_and_get_cutout_default(self):
        with TemporaryDirectory() as temp:
            profile = Profile(temp)
            profile.path.write_text('{"settings":{"floating":false,"expression":"cry"},"history":[]}', encoding="utf-8")
            settings, _ = profile.read()
        self.assertFalse(settings.floating)
        self.assertTrue(settings.remove_background)
        self.assertFalse(settings.stroll)
        self.assertEqual(settings.accessory, "")

    def test_walk_turns_before_moving_beyond_desktop_edges(self):
        self.assertEqual(walk_step(1, -1, 100, 4), (0, 1))
        self.assertEqual(walk_step(98, 1, 100, 4), (100, -1))
        self.assertEqual(walk_step(7, 1, 100, 4), (11, 1))

    def test_accessories_have_independent_shapes_and_positions(self):
        source = Image.new("RGBA", (90, 80))
        images = [
            PetAnimation(source, 144, (choice, x, y)).still.tobytes()
            for choice, x, y in (
                ("", 0, 0), ("hat", 200, 100), ("hat", 650, 100),
                ("star_clip", 750, 150), ("bow_clip", 750, 150), ("bell", 500, 800),
            )
        ]
        self.assertEqual(len(set(images)), 6)

    def test_large_hats_resize_without_clipping_at_the_edge(self):
        source = Image.new("RGBA", (90, 90))
        small = PetAnimation(source, 144, ("hat", 0, 0), 50).still.getbbox()
        large = PetAnimation(source, 144, ("hat", 0, 0), 160).still.getbbox()
        self.assertGreater(large[2] - large[0], 2 * (small[2] - small[0]))
        self.assertGreater(large[0], 0)
        self.assertGreater(large[1], 0)

    def test_old_scarf_becomes_no_accessory_and_saved_scale_is_bounded(self):
        self.assertEqual(settings_from_dict({"accessory": "scarf", "accessory_y": 700}).accessory, "")
        self.assertEqual(settings_from_dict({"accessory": "hat"}).accessory_scale, 100)
        self.assertEqual(settings_from_dict({"accessory": "star_clip", "accessory_scale": 270}).accessory_scale, 160)


class RecordsTests(unittest.TestCase):
    def test_focus_can_finish_early_or_at_the_deadline(self):
        counter = [10.0]
        clock = FocusClock(lambda: counter[0], lambda: datetime(2026, 12, 5, 14, 32))
        self.assertTrue(clock.start(60))
        self.assertFalse(clock.start(20))
        counter[0] += 18.25
        self.assertEqual(clock.remaining(), 42)
        self.assertEqual(clock.finish(), FocusRecord("2026-12-05T14:32:00", 18, False))
        self.assertIsNone(clock.finish())
        clock.start(60)
        counter[0] += 63
        self.assertEqual(clock.remaining(), 0)
        self.assertEqual(clock.finish().seconds, 60)

    def test_profile_can_restore_pet_position_image_and_history(self):
        with TemporaryDirectory() as temporary:
            profile = Profile(temporary)
            self.assertEqual(profile.read(), (Settings(), []))
            settings = Settings(name="豆豆", size=180, x=310, y=225, custom_image=True, visible=True, accessory="hat")
            records = [FocusRecord("2026-12-05T20:30:00", 300, True)]
            profile.save_image(Image.new("RGBA", (3, 4), (50, 60, 70, 255)))
            profile.write(settings, records)
            reopened = Profile(temporary)
            self.assertEqual(reopened.read(), (settings, records))
            self.assertEqual(read_pet_image(reopened.image_path).size, (3, 4))

    def test_summary_includes_only_sessions_started_on_that_day(self):
        records = [
            FocusRecord("2026-12-05T08:30:00", 720, True),
            FocusRecord("2026-12-05T09:45:00", 60, False),
            FocusRecord("2026-12-04T22:00:00", 3, False),
        ]
        self.assertEqual(today_summary(records, date(2026, 12, 5)), (2, 780))


class DeskDataTests(unittest.TestCase):
    def test_second_pet_id_restores_and_can_be_cleared_without_losing_favorites(self):
        with TemporaryDirectory() as temporary:
            desk = DeskData(temporary)
            first = desk.favorite(Settings(name="主桌宠", x=20), Image.new("RGBA", (5, 4), "#e6cbac"))
            second = desk.favorite(Settings(name="第二只", x=420), Image.new("RGBA", (5, 4), "#a49ac6"))
            desk.set_second_pet(second)
            reopened = DeskData(temporary)
            self.assertEqual(reopened.second_pet_id, second)
            self.assertEqual((reopened.companions[first].x, reopened.companions[second].x), (20, 420))
            reopened.set_second_pet("")
            after_recall = DeskData(temporary)
            self.assertEqual(after_recall.second_pet_id, "")
            self.assertEqual(set(after_recall.companions), {first, second})

    def test_invalid_second_pet_id_in_old_data_is_ignored(self):
        with TemporaryDirectory() as temporary:
            desk = DeskData(temporary)
            desk.path.write_text('{"second_pet_id":"missing","companions":{}}', encoding="utf-8")
            self.assertEqual(DeskData(temporary).second_pet_id, "")

    def test_delete_favorite_clears_second_pet_and_its_managed_image(self):
        with TemporaryDirectory() as temporary:
            desk = DeskData(temporary)
            image = Image.new("RGBA", (5, 5), "white")
            keep = desk.favorite(Settings(name="保留"), image)
            delete = desk.favorite(Settings(name="第二只"), image)
            desk.set_second_pet(delete)
            with patch.object(desk, "write", side_effect=OSError("write failed")):
                with self.assertRaises(OSError):
                    desk.delete_companion(delete)
            self.assertEqual(desk.second_pet_id, delete)
            self.assertTrue(desk.image_path(delete).is_file())

            self.assertTrue(desk.delete_companion(delete))
            reopened = DeskData(temporary)
            self.assertEqual(set(reopened.companions), {keep})
            self.assertEqual(reopened.second_pet_id, "")
            self.assertFalse(reopened.image_path(delete).exists())
            self.assertTrue(reopened.image_path(keep).is_file())

    def test_companions_restore_distinct_images_positions_and_accessories(self):
        with TemporaryDirectory() as temporary:
            desk = DeskData(temporary)
            first = Settings(name="栗子", x=80, y=190, accessory="hat", accessory_x=330, accessory_scale=135)
            first_id = desk.favorite(first, Image.new("RGBA", (5, 4), "#e6cbac"))
            first.pet_id = first_id
            first.x = 102
            desk.remember_pet(first)
            second_id = desk.favorite(Settings(name="米米", size=200), Image.new("RGBA", (4, 8), "#a49ac6"))
            reopened = DeskData(temporary)
            restored, base = reopened.load_pet(first_id)
            self.assertEqual((restored.name, restored.x, restored.accessory, restored.accessory_x), ("栗子", 102, "hat", 330))
            self.assertEqual(restored.accessory_scale, 135)
            self.assertEqual(base.size, (5, 4))
            restored_second, second_image = reopened.load_pet(second_id)
            self.assertEqual((restored_second.name, restored_second.size, second_image.size), ("米米", 200, (4, 8)))

    def test_memo_pinning_and_completion_survive_reopen(self):
        with TemporaryDirectory() as temporary:
            desk = DeskData(temporary)
            first = desk.add_memo("交 Python 作业")
            second = desk.add_memo("带充电器")
            desk.pin_memo(first)
            self.assertEqual(DeskData(temporary).pinned, first)
            desk.complete_memo(first)
            reopened = DeskData(temporary)
            self.assertTrue(reopened.notes[first].done)
            self.assertFalse(reopened.notes[second].done)
            self.assertEqual(reopened.pinned, "")

    def test_delete_pinned_memo_updates_the_list_and_clears_the_pin(self):
        with TemporaryDirectory() as temporary:
            desk = DeskData(temporary)
            keep = desk.add_memo("保留")
            delete = desk.add_memo("删除")
            with patch.object(desk, "write", side_effect=OSError("write failed")):
                with self.assertRaises(OSError):
                    desk.delete_memo(delete)
            self.assertIn(delete, desk.notes)
            self.assertEqual(desk.pinned, delete)

            desk.delete_memo(delete)
            reopened = DeskData(temporary)
            self.assertEqual(set(reopened.notes), {keep})
            self.assertEqual(reopened.pinned, "")

    def test_journal_preserves_reflections_by_day_and_crosses_year_boundary(self):
        with TemporaryDirectory() as temporary:
            desk = DeskData(temporary)
            day = date(2026, 12, 21)
            desk.save_reflection(day, "今天完成了两节课。")
            desk.save_reflection(date(2026, 12, 22), "留待明天。")
            desk.save_reflection(date(2026, 12, 22), "")
            self.assertEqual(DeskData(temporary).journal, {"2026-12-21": "今天完成了两节课。"})
            self.assertEqual(adjacent_month(day, 1), date(2027, 1, 1))
        records = [FocusRecord("2026-12-21T21:09:00", 71, False)]
        self.assertEqual(sessions_by_day(records), {day: records})


class GifAndOutfitTests(unittest.TestCase):
    def test_gif_accessories_follow_the_opaque_character_and_can_be_fixed_in_place(self):
        frames = [Image.new("RGBA", (100, 100)) for _ in range(2)]
        for index, image in enumerate(frames):
            offset_x, offset_y = 20 * index, 10 * index
            ImageDraw.Draw(image).ellipse((20 + offset_x, 18 + offset_y, 55 + offset_x, 78 + offset_y), fill="white")
        media = PetMedia(tuple(frames), (100, 120))
        layers = [layer("hat", 380, 220), layer("bell", 410, 660)]
        following = GifAnimation(media, 144, layers, cutout=True)
        fixed = GifAnimation(media, 144, layers, cutout=True, follow=False)
        self.assertEqual(following.outfit_at(0), layers)
        for original, moved in zip(layers, following.outfit_at(1)):
            self.assertAlmostEqual(moved["x"] - original["x"], 200, delta=5)
            self.assertAlmostEqual(moved["y"] - original["y"], 100, delta=5)
        self.assertEqual(fixed.outfit_at(1), layers)
        self.assertNotEqual(following.frame(.13).tobytes(), fixed.frame(.13).tobytes())

    def test_gif_follow_option_is_saved_and_defaults_on_for_older_profiles(self):
        self.assertTrue(settings_from_dict({"gif": True}).follow_gif)
        with TemporaryDirectory() as temporary:
            profile = Profile(temporary)
            profile.write(Settings(gif=True, follow_gif=False), [])
            self.assertFalse(profile.read()[0].follow_gif)

    def test_gif_cutout_removes_row_bands_and_preserves_white_inside_character(self):
        source = Image.new("RGBA", (110, 100))
        draw = ImageDraw.Draw(source)
        for y in range(100):
            shade = 181 if y < 25 or y >= 75 else 242
            draw.line((0, y, 109, y), fill=(shade, shade, shade, 255))
        draw.ellipse((25, 19, 85, 82), fill="white", outline="#593935", width=5)
        media = PetMedia((source,), (40,))
        uncut = media.gif_frame(0, False)
        result = media.gif_frame(0, True)
        self.assertIs(uncut, source)
        self.assertEqual(result.size, source.size)
        self.assertTrue(all(result.getpixel((2, y))[3] == 0 for y in (0, 30, 60, 99)))
        self.assertEqual(result.getpixel((55, 52)), (255, 255, 255, 255))

    def test_transparent_gif_loops_with_source_delays_and_fixed_frame_size(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "pet.gif"
            first = Image.new("RGBA", (40, 30))
            second = first.copy()
            ImageDraw.Draw(first).rectangle((4, 8, 20, 22), fill="red")
            ImageDraw.Draw(second).rectangle((15, 6, 31, 25), fill="blue")
            first.save(path, save_all=True, append_images=[second], duration=[80, 200], loop=0, disposal=2)
            media = read_pet_media(path)
            self.assertEqual(media.durations, (80, 200))
            self.assertEqual(media.frames[0].size, media.frames[1].size)
            animation = GifAnimation(media, 140, PRESETS["雨天款"], False)
            self.assertIs(animation.frame(.06), animation.still)
            self.assertIs(animation.frame(.29), animation.still)
            self.assertNotEqual(animation.frame(.10).tobytes(), animation.still.tobytes())
            self.assertEqual(animation.frame(.10).size, animation.still.size)
            self.assertEqual(animation.frame(.10).getchannel("A").getextrema(), (0, 255))
            desk = DeskData(folder)
            key = desk.favorite(Settings(gif=True), media.first, media.gif)
            settings, restored = DeskData(folder).load_media(key)
            self.assertTrue(settings.gif)
            self.assertEqual(restored.gif, path.read_bytes())
            self.assertEqual(restored.durations, media.durations)

    def test_static_pet_keeps_old_single_accessory_and_named_outfit_saves_all_layers(self):
        previous = settings_from_dict({"accessory": "hat", "accessory_x": 330, "accessory_scale": 140})
        self.assertEqual(current_outfit(previous), [layer("hat", 330, 500, 140)])
        self.assertEqual(len(PRESETS), 10)
        self.assertTrue(all(len(normalize_outfit(preset)) == 2 for preset in PRESETS.values()))
        with TemporaryDirectory() as folder:
            desk = DeskData(folder)
            pieces = normalize_outfit(PRESETS["日常休闲"])
            pieces[1]["x"] += 20
            pieces[1]["scale"] = 75
            desk.save_outfit("我的帽子", pieces)
            self.assertEqual(DeskData(folder).outfits["我的帽子"], pieces)


if __name__ == "__main__":
    unittest.main()
