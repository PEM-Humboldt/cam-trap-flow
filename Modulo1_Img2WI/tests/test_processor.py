# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

MODULE_ROOT = str(Path(__file__).resolve().parents[1])
if MODULE_ROOT not in sys.path:
    sys.path.insert(0, MODULE_ROOT)

from app import processor


class TimestampPolicyTests(unittest.TestCase):
    def test_embedded_camera_time_preserves_wall_clock(self):
        parsed = processor._parse_creation_time("2022-01-04T08:11:10.000000Z")
        self.assertEqual(parsed, datetime(2022, 1, 4, 8, 11, 10))

    def test_avi_start_uses_modification_time_minus_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "camera.AVI"
            video.touch()
            expected_end = datetime(2025, 6, 26, 16, 33, 46)
            os.utime(video, (time.mktime(expected_end.timetuple()),) * 2)

            start, source, warning = processor._determine_start_datetime(
                video,
                {"creation_time": None, "duration_seconds": 60.73},
            )

            self.assertEqual(start, datetime(2025, 6, 26, 16, 32, 46))
            self.assertIn("reloj de cámara", source)
            self.assertIsNone(warning)

    def test_subseconds_are_written_to_all_relevant_exif_fields(self):
        exif = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}
        expected = datetime(2025, 5, 14, 14, 8, 14, 500000)

        with patch.object(processor.piexif, "load", return_value=exif), \
             patch.object(processor.piexif, "dump", return_value=b"exif"), \
             patch.object(processor.piexif, "insert"):
            processor._write_exif_datetime(Path("frame.jpg"), expected)

        tags = exif["Exif"]
        self.assertEqual(tags[processor.piexif.ExifIFD.DateTimeOriginal], "2025:05:14 14:08:14")
        self.assertEqual(tags[processor.piexif.ExifIFD.SubSecTime], "500000")
        self.assertEqual(tags[processor.piexif.ExifIFD.SubSecTimeOriginal], "500000")
        self.assertEqual(tags[processor.piexif.ExifIFD.SubSecTimeDigitized], "500000")


class ProcessingContractTests(unittest.TestCase):
    def test_cancel_removes_new_output_folder_and_returns_no_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input"
            source.mkdir()
            (source / "video.mp4").touch()
            output = root / "new-output"

            with patch.object(processor, "_find_binary", return_value="ffmpeg"):
                result = processor.process_videos(
                    source,
                    output,
                    update_status=None,
                    update_progress=None,
                    should_cancel=lambda: True,
                )

            self.assertEqual(result.status, "cancelled")
            self.assertEqual(result.images_generated, 0)
            self.assertTrue(result.output_removed)
            self.assertFalse(output.exists())

    def test_video_errors_do_not_prevent_attempting_the_rest_of_the_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input"
            source.mkdir()
            (source / "one.mp4").touch()
            (source / "two.mov").touch()
            output = root / "output"

            failed = processor.FrameExtractionResult(error="fallo controlado")
            video_info = {
                "duration": "00:00:01",
                "duration_seconds": 1.0,
                "creation_time": datetime(2026, 1, 1, 12, 0, 0),
                "encoder": None,
            }
            with patch.object(processor, "_find_binary", return_value="ffmpeg"), \
                 patch.object(processor, "_probe_video_info", return_value=video_info), \
                 patch.object(processor, "_extract_frames_ffmpeg", return_value=failed) as extraction:
                result = processor.process_videos(
                    source,
                    output,
                    update_status=None,
                    update_progress=None,
                )

            self.assertEqual(extraction.call_count, 2)
            self.assertEqual(result.status, "failed")
            self.assertEqual(result.videos_attempted, 2)
            self.assertEqual(result.videos_failed, 2)
            self.assertEqual(result.images_generated, 0)


class FrameExtractionCommandTests(unittest.TestCase):
    def test_jpeg_pixel_format_is_fixed_for_every_video_format(self):
        # Regresión: AVI Motion JPEG que declaran yuvj422p y entregan yuvj420p
        # generaban colores erróneos con FFmpeg 8.1 si no se fijaba el formato.
        for name in ("camera.AVI", "camera.MP4", "camera.MOV"):
            with self.subTest(video=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ffmpeg = root / "ffmpeg.exe"
                ffmpeg.touch()
                commands = []

                def fake_popen(cmd, *args, **kwargs):
                    commands.append(cmd)
                    raise OSError("sin ejecutar FFmpeg en la prueba")

                with patch.object(processor.subprocess, "Popen", side_effect=fake_popen):
                    processor._extract_frames_ffmpeg(str(ffmpeg), root / name, root / "out", 1.0)

                video_filter = commands[0][commands[0].index("-vf") + 1]
                self.assertEqual(video_filter.split(","), ["fps=1.0", "format=yuvj420p", "showinfo"])


if __name__ == "__main__":
    unittest.main()
