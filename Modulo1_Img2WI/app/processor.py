# Copyright (c) 2025-2026 Instituto de Investigación de Recursos Biológicos Alexander von Humboldt (Red OTUS).
# SPDX-License-Identifier: GPL-3.0-or-later

"""Extrae imágenes con FFmpeg y registra la hora local de captura en EXIF."""

import os
import re
import sys
import time
import shutil
import tempfile
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Optional

import piexif

# Versión SemVer mostrada en la interfaz y registrada en el ejecutable.
APP_VERSION = "1.1.0"

VIDEO_EXTS = frozenset({".mp4", ".mov", ".avi", ".mkv", ".wmv", ".asf", ".m4v", ".3gp"})

# Formatos verificados con videos de campo, incluida la fecha escrita en EXIF.
VALIDATED_VIDEO_EXTS = frozenset({".mp4", ".mov", ".avi"})

# Respaldo excepcional cuando faltan fecha embebida y duración legible.
MTIME_FALLBACK_BUFFER_SECONDS = 29


@dataclass
class ProcessingResult:
    """Estado, conteos e incidencias de un lote."""

    status: str
    videos_found: int = 0
    videos_attempted: int = 0
    videos_succeeded: int = 0
    videos_failed: int = 0
    images_generated: int = 0
    elapsed_seconds: float = 0.0
    failed_videos: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    output_removed: bool = False

    @property
    def cancelled(self) -> bool:
        return self.status == "cancelled"


@dataclass
class FrameExtractionResult:
    """Resultado interno de la extracción de un único video."""

    frames: List[Path] = field(default_factory=list)
    pts_times: List[float] = field(default_factory=list)
    cancelled: bool = False
    error: Optional[str] = None


# Descubrimiento de FFmpeg y FFprobe

def _find_binary(name: str) -> str:
    """Busca el ejecutable en el paquete, junto al módulo y en PATH, en ese orden."""
    exe = f"{name}.exe" if os.name == "nt" else name
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        for rel in (exe, Path("bin") / exe):
            cand = Path(meipass) / rel
            if cand.exists():
                return str(cand)
    base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
    for rel in (Path("bin") / exe, Path(exe)):
        cand = base / rel
        if cand.exists():
            return str(cand)
    return shutil.which(exe) or ""


def _fps_from_offset(offset) -> float:
    """Convierte el intervalo en imágenes por segundo. Usa 1 fps si el valor no es válido."""
    try:
        if offset is None:
            return 1.0
        off = float(offset)
        return 1.0 / off if off > 0 else 1.0
    except Exception:
        return 1.0


# Extracción de fotogramas

_PTS_TIME_RE = re.compile(rb"pts_time:([0-9.]+)")


def _extract_frames_ffmpeg(ffmpeg_bin: str, video_path: Path, out_dir: Path,
                            fps: float, update_status=None, should_cancel=None):
    """Extrae imágenes en un directorio temporal y recupera sus tiempos relativos.

    Al moverlas a la salida, continúa la numeración para evitar colisiones entre videos con el mismo nombre base.
    """
    if not ffmpeg_bin or not Path(ffmpeg_bin).exists():
        message = f"FFmpeg no encontrado. Ruta: '{ffmpeg_bin}'"
        update_status and update_status(f"❌ {message}")
        return FrameExtractionResult(error=message)

    out_dir.mkdir(parents=True, exist_ok=True)
    video_stem = Path(video_path).stem
    tmp_dir = Path(tempfile.mkdtemp(prefix="img2wi_", dir=str(out_dir)))

    try:
        pattern = tmp_dir / "frame_%06d.jpg"
        # Se fija el formato de píxel antes del codificador JPEG. Algunos AVI Motion JPEG
        # declaran yuvj422p, pero sus fotogramas llegan en yuvj420p; FFmpeg 8.1 reconfigura
        # los filtros y el codificador, ya iniciado en 4:2:2, lee mal el color (imágenes
        # verdes o magenta, distintas en cada ejecución). En MP4 y MOV no cambia el resultado.
        filters = [f"fps={fps}", "format=yuvj420p", "showinfo"]
        cmd = [
            ffmpeg_bin, "-hide_banner", "-loglevel", "info", "-nostdin", "-y",
            "-fflags", "+genpts", "-i", str(video_path),
            "-vsync", "vfr", "-vf", ",".join(filters), str(pattern),
        ]
        creationflags = 0x08000000 if os.name == "nt" else 0

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
            )

            stdout = b""
            stderr = b""
            while True:
                if should_cancel and should_cancel():
                    proc.terminate()
                    try:
                        stdout, stderr = proc.communicate(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        stdout, stderr = proc.communicate()
                    return FrameExtractionResult(cancelled=True)
                try:
                    stdout, stderr = proc.communicate(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    continue

            if proc.returncode != 0:
                detail = stderr.decode("utf-8", errors="ignore") if stderr else ""
                message = (
                    f"FFmpeg falló con '{video_path.name}'. "
                    f"Código: {proc.returncode}. {detail[:400]}"
                )
                update_status and update_status(f"❌ {message}")
                return FrameExtractionResult(error=message)
        except Exception as e:
            message = f"Error inesperado con FFmpeg para '{video_path.name}': {e}"
            update_status and update_status(f"❌ {message}")
            return FrameExtractionResult(error=message)

        temp_frames = sorted(tmp_dir.glob("frame_*.jpg"), key=lambda p: p.name)
        if not temp_frames:
            message = f"FFmpeg no produjo imágenes para '{video_path.name}'."
            update_status and update_status(f"❌ {message}")
            return FrameExtractionResult(error=message)

        pts_times = [float(m) for m in _PTS_TIME_RE.findall(stderr or b"")]
        if len(pts_times) != len(temp_frames):
            # Si la salida de showinfo no coincide con las imágenes, estimar sus tiempos.
            update_status and update_status(
                f"⚠️ No se pudo calcular el tiempo exacto de cada imagen de '{video_path.name}'; "
                "se usó un cálculo aproximado uniforme (esto no afecta la validez de las demás imágenes)."
            )
            step = 1.0 / fps if fps and fps > 0 else 1.0
            pts_times = [i * step for i in range(len(temp_frames))]

        # El sufijo identifica el formato del video de origen.
        ext_tag = Path(video_path).suffix.lstrip(".").upper()
        next_idx = _next_index_for_prefix(out_dir, video_stem)
        produced = []
        for frame in temp_frames:
            if should_cancel and should_cancel():
                for created in produced:
                    created.unlink(missing_ok=True)
                return FrameExtractionResult(cancelled=True)
            target = out_dir / f"{video_stem}_{next_idx:06d}_{ext_tag}.jpg"
            while target.exists():
                next_idx += 1
                target = out_dir / f"{video_stem}_{next_idx:06d}_{ext_tag}.jpg"
            shutil.move(str(frame), str(target))
            produced.append(target)
            next_idx += 1

        return FrameExtractionResult(frames=produced, pts_times=pts_times)

    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# Escritura y verificación de metadatos EXIF

def _write_exif_datetime(image_path: Path, dt: datetime, source_video: str = None,
                          encoder: str = None) -> None:
    """Guarda la fecha, los subsegundos y el origen en EXIF sin recodificar el JPEG."""
    ts = dt.strftime("%Y:%m:%d %H:%M:%S")
    # EXIF separa la parte entera y la fracción de segundo. Se escriben seis
    # dígitos para que intervalos como 0,5 s permanezcan inequívocos.
    subsec = f"{dt.microsecond:06d}"
    try:
        exif_dict = piexif.load(str(image_path))
    except Exception:
        exif_dict = {"0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None}

    exif_dict.setdefault("0th", {})[piexif.ImageIFD.DateTime] = ts
    exif_dict.setdefault("Exif", {})[piexif.ExifIFD.DateTimeOriginal] = ts
    exif_dict["Exif"][piexif.ExifIFD.DateTimeDigitized] = ts
    exif_dict["Exif"][piexif.ExifIFD.SubSecTime] = subsec
    exif_dict["Exif"][piexif.ExifIFD.SubSecTimeOriginal] = subsec
    exif_dict["Exif"][piexif.ExifIFD.SubSecTimeDigitized] = subsec

    if source_video:
        exif_dict["0th"][piexif.ImageIFD.ImageDescription] = f"Extraido de video: {source_video}"
    if encoder:
        exif_dict["0th"][piexif.ImageIFD.Software] = f"Img2WI (encoder origen: {encoder})"

    piexif.insert(piexif.dump(exif_dict), str(image_path))


def _exif_datetime_matches(image_path: Path, expected: datetime) -> bool:
    """Comprueba fecha completa y microsegundos contra el valor esperado."""
    exif = piexif.load(str(image_path)).get("Exif", {})
    expected_main = expected.strftime("%Y:%m:%d %H:%M:%S").encode("ascii")
    expected_subsec = f"{expected.microsecond:06d}".encode("ascii")
    return (
        exif.get(piexif.ExifIFD.DateTimeOriginal) == expected_main
        and exif.get(piexif.ExifIFD.DateTimeDigitized) == expected_main
        and exif.get(piexif.ExifIFD.SubSecTimeOriginal) == expected_subsec
        and exif.get(piexif.ExifIFD.SubSecTimeDigitized) == expected_subsec
    )


def _set_file_times(image_path: Path, dt: datetime) -> None:
    """Alinea las fechas del archivo con la captura. En Windows, también ajusta la creación mediante SetFileTime."""
    if os.name != "nt":
        ts = time.mktime(dt.timetuple()) + (dt.microsecond / 1_000_000)
        os.utime(image_path, (ts, ts))
        return

    import ctypes
    from ctypes import wintypes

    # Convertir la hora local a FILETIME: unidades de 100 ns desde 1601 UTC.
    epoch_secs = time.mktime(dt.timetuple()) + (dt.microsecond / 1_000_000)
    intervals = int((epoch_secs + 11644473600) * 10_000_000)
    low = intervals & 0xFFFFFFFF
    high = intervals >> 32
    ft = wintypes.FILETIME(low, high)

    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x80

    handle = ctypes.windll.kernel32.CreateFileW(
        str(image_path), GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, None,
        OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None,
    )
    if handle in (0, -1):
        raise OSError(f"No se pudo abrir '{image_path.name}' para ajustar sus fechas.")
    try:
        ok = ctypes.windll.kernel32.SetFileTime(handle, ctypes.byref(ft), ctypes.byref(ft), ctypes.byref(ft))
        if not ok:
            raise OSError(f"SetFileTime falló para '{image_path.name}'.")
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


# Nomenclatura y asignación de índices

def _parse_index_from_name(p: Path, video_stem: str) -> int:
    """Devuelve el consecutivo del nombre de imagen o -1 si el patrón no coincide."""
    try:
        m = re.match(rf"^{re.escape(video_stem)}_(\d{{6}})_[A-Za-z0-9]+$", p.stem)
        return int(m.group(1)) if m else -1
    except Exception:
        return -1


def _next_index_for_prefix(out_dir: Path, video_stem: str) -> int:
    """Devuelve el mayor consecutivo del prefijo más uno, o 1 si aún no hay imágenes."""
    max_idx = 0
    for p in out_dir.glob(f"{video_stem}_*.*"):
        if p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            continue
        idx = _parse_index_from_name(p, video_stem)
        if idx > max_idx:
            max_idx = idx
    return max_idx + 1


# Lectura de duración y metadatos del video

_CREATION_TIME_RE = re.compile(r"creation_time\s*:\s*(\S+)")
_ENCODER_RE = re.compile(r"encoder\s*:\s*(.+)")


def _parse_creation_time(raw: str):
    """Lee la fecha del contenedor como hora local de cámara, sin aplicar el desfase de zona."""
    try:
        normalized = raw.strip()
        if normalized.endswith("Z"):
            normalized = normalized[:-1] + "+00:00"
        dt = datetime.fromisoformat(normalized)
        return dt.replace(tzinfo=None)
    except Exception:
        return None


def _parse_duration_seconds(raw: str) -> Optional[float]:
    """Convierte `HH:MM:SS(.fracción)` a segundos."""
    try:
        hours, minutes, seconds = raw.strip().split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except (AttributeError, TypeError, ValueError):
        return None


def _probe_video_info(ffprobe_bin: str, ffmpeg_bin: str, video: Path) -> dict:
    """Lee duración, fecha de creación y codificador con FFprobe, con FFmpeg como respaldo."""
    info = {
        "duration": "desconocida",
        "duration_seconds": None,
        "creation_time": None,
        "encoder": None,
    }
    creationflags = 0x08000000 if os.name == "nt" else 0

    # ffprobe ofrece salida estructurada y es la fuente preferida.
    if ffprobe_bin and Path(ffprobe_bin).exists():
        try:
            pr = subprocess.run(
                [ffprobe_bin, "-v", "error", "-show_entries",
                 "format=duration:format_tags=creation_time,encoder",
                 "-of", "default=noprint_wrappers=1", str(video)],
                capture_output=True, check=True, creationflags=creationflags,
            )
            txt = (pr.stdout or b"").decode("utf-8", errors="ignore")
            for line in txt.splitlines():
                if line.startswith("duration="):
                    try:
                        duration_seconds = float(line.split("=", 1)[1])
                        info["duration_seconds"] = duration_seconds
                        info["duration"] = _secs_to_hms(duration_seconds)
                    except ValueError:
                        pass
                elif line.startswith("TAG:creation_time="):
                    info["creation_time"] = _parse_creation_time(line.split("=", 1)[1])
                elif line.startswith("TAG:encoder="):
                    info["encoder"] = line.split("=", 1)[1].strip() or None
        except Exception:
            pass

    # FFmpeg actúa como respaldo cuando ffprobe no está disponible o no basta.
    if (info["duration_seconds"] is None or info["creation_time"] is None) \
            and ffmpeg_bin and Path(ffmpeg_bin).exists():
        try:
            pr = subprocess.run(
                [ffmpeg_bin, "-hide_banner", "-i", str(video)],
                capture_output=True, check=False, creationflags=creationflags,
            )
            err = (pr.stderr or b"").decode("utf-8", errors="ignore")

            if info["duration_seconds"] is None:
                for line in err.splitlines():
                    if "Duration:" in line:
                        # Ejemplo: "  Duration: 00:00:12.34, start: 0.000000, bitrate: ..."
                        part = line.split("Duration:", 1)[1].split(",", 1)[0].strip()
                        info["duration_seconds"] = _parse_duration_seconds(part)
                        if info["duration_seconds"] is not None:
                            info["duration"] = _secs_to_hms(info["duration_seconds"])
                        break

            if info["creation_time"] is None:
                m = _CREATION_TIME_RE.search(err)
                if m:
                    info["creation_time"] = _parse_creation_time(m.group(1))

            if info["encoder"] is None:
                m = _ENCODER_RE.search(err)
                if m:
                    info["encoder"] = m.group(1).strip() or None
        except Exception:
            pass

    return info


def _secs_to_hms(secs: float) -> str:
    """Formatea una duración en segundos enteros como HH:MM:SS."""
    secs = max(0, int(secs))
    h = secs // 3600
    m = (secs % 3600) // 60
    s = secs % 60
    return f"{h:02d}:{m:02d}:{s:02d}"


def _determine_start_datetime(video: Path, video_info: dict):
    """Resuelve la fecha inicial según las reglas institucionales aprobadas."""
    embedded = video_info.get("creation_time")
    if embedded is not None:
        return (
            embedded,
            "fecha de creación del contenedor, preservada como hora local de la cámara",
            None,
        )

    modification_time = datetime.fromtimestamp(os.path.getmtime(video))
    duration_seconds = video_info.get("duration_seconds")
    if duration_seconds is not None and duration_seconds > 0:
        # La duración del contenedor puede incluir una fracción ausente en el reloj de la cámara.
        camera_duration_seconds = int(duration_seconds)
        return (
            modification_time - timedelta(seconds=camera_duration_seconds),
            "fecha de modificación menos la duración del reloj de cámara",
            None,
        )

    warning = (
        f"No se pudo determinar la duración de '{video.name}'. Se aplicó el respaldo "
        f"de {MTIME_FALLBACK_BUFFER_SECONDS} segundos; revise manualmente la fecha resultante."
    )
    return (
        modification_time - timedelta(seconds=MTIME_FALLBACK_BUFFER_SECONDS),
        "fecha de modificación con respaldo temporal",
        warning,
    )


# Coordinación del lote

def process_videos(input_path: Path, output_path: Path, update_status, update_progress,
                    offset=None, should_cancel=None):
    """Extrae un lote de imágenes, informa el avance y admite cancelación."""
    input_path = Path(input_path)
    output_path = Path(output_path)
    started_at = time.time()
    video_paths = sorted((p for p in input_path.rglob("*") if p.suffix.lower() in VIDEO_EXTS),
                         key=lambda x: str(x).lower())
    total_videos = len(video_paths)

    if total_videos == 0:
        formatos = ", ".join(sorted(e.lstrip(".").upper() for e in VIDEO_EXTS))
        update_status and update_status(
            f"⚠️ No se encontraron videos ({formatos}) en la carpeta seleccionada."
        )
        return ProcessingResult(status="empty")
    update_status and update_status(f"📁 Se encontraron {total_videos} video(s) para procesar.")

    ffmpeg_bin = _find_binary("ffmpeg")
    ffprobe_bin = _find_binary("ffprobe")
    if not ffmpeg_bin:
        update_status and update_status(
            "❌ No se encontró el componente de extracción de video (FFmpeg). "
            "No es posible continuar; verifica que la aplicación esté instalada correctamente."
        )
        return ProcessingResult(
            status="failed",
            videos_found=total_videos,
            elapsed_seconds=round(time.time() - started_at, 2),
        )
    update_status and update_status("🎬 Motor de extracción listo. Iniciando procesamiento…")

    fps = _fps_from_offset(offset)
    output_existed_before = output_path.exists()
    output_path.mkdir(parents=True, exist_ok=True)
    produced_with_expected = []
    created_this_run = []
    failed_videos = []
    warnings = []
    videos_succeeded = 0
    cancelled = False

    videos_attempted = 0
    for i, video_path in enumerate(video_paths, start=1):
        if should_cancel and should_cancel():
            cancelled = True
            break
        videos_attempted = i
        try:
            vinfo = _probe_video_info(ffprobe_bin, ffmpeg_bin, video_path)
            update_status and update_status(
                f"▶️ Procesando video {i} de {total_videos}: '{video_path.name}' (duración {vinfo['duration']})"
            )

            start_dt, fuente, date_warning = _determine_start_datetime(video_path, vinfo)
            if date_warning:
                warnings.append(date_warning)
                update_status and update_status(f"⚠️ {date_warning}")

            update_status and update_status(
                f"🕒 Fecha asignada a las imágenes de este video (metadata EXIF y fecha de archivo): "
                f"{start_dt.strftime('%d/%m/%Y %H:%M:%S.%f')[:-3]} — fuente: {fuente}."
            )

            extraction = _extract_frames_ffmpeg(
                ffmpeg_bin,
                video_path,
                output_path,
                fps,
                update_status,
                should_cancel=should_cancel,
            )
            if extraction.cancelled:
                cancelled = True
                break
            if extraction.error or not extraction.frames:
                failed_videos.append(video_path.name)
                try:
                    update_progress and update_progress(int(i / max(total_videos, 1) * 100))
                except Exception:
                    pass
                continue

            created_this_run.extend(extraction.frames)
            video_expected = []
            metadata_error = None
            try:
                source_video = video_path.relative_to(input_path).as_posix()
            except ValueError:
                source_video = video_path.name

            for img_path, pts in zip(extraction.frames, extraction.pts_times):
                if should_cancel and should_cancel():
                    cancelled = True
                    break
                frame_dt = start_dt + timedelta(seconds=pts)
                try:
                    _write_exif_datetime(
                        img_path,
                        frame_dt,
                        source_video=source_video,
                        encoder=vinfo["encoder"],
                    )
                    _set_file_times(img_path, frame_dt)
                    if not _exif_datetime_matches(img_path, frame_dt):
                        raise ValueError("el EXIF escrito no coincide con el timestamp esperado")
                    video_expected.append((img_path, frame_dt))
                except Exception as e:
                    metadata_error = f"No se pudo asignar o verificar la fecha de '{img_path.name}': {e}"
                    break

            if cancelled:
                break

            if metadata_error:
                update_status and update_status(f"❌ {metadata_error}")
                failed_videos.append(video_path.name)
                for generated in extraction.frames:
                    try:
                        generated.unlink(missing_ok=True)
                    except OSError:
                        pass
                created_this_run = [p for p in created_this_run if p.exists()]
                try:
                    update_progress and update_progress(int(i / max(total_videos, 1) * 100))
                except Exception:
                    pass
                continue

            first_dt = video_expected[0][1]
            update_status and update_status(
                f"📷 Ejemplo: '{extraction.frames[0].name}' → fecha registrada: "
                f"{first_dt.strftime('%d/%m/%Y %H:%M:%S.%f')[:-3]}"
            )
            update_status and update_status(
                f"✅ {len(extraction.frames)} imágenes generadas desde '{video_path.name}'."
            )
            produced_with_expected.extend(video_expected)
            videos_succeeded += 1

            # El progreso del lote se calcula por videos terminados.
            try:
                update_progress and update_progress(int(i / max(total_videos, 1) * 100))
            except Exception:
                pass

        except PermissionError as e:
            failed_videos.append(video_path.name)
            update_status and update_status(
                f"❌ Permiso denegado al escribir en la carpeta de salida ({e}). "
                "Se detiene el lote — cierra programas que puedan estar usando esa carpeta "
                "(o revisa permisos de escritura) e inténtalo de nuevo."
            )
            break
        except OSError as e:
            failed_videos.append(video_path.name)
            update_status and update_status(
                f"❌ Error del sistema de archivos ({e}). Se detiene el lote — "
                "esto suele indicar disco lleno o una ruta inválida, no un problema con este video en particular."
            )
            break
        except Exception as e:
            failed_videos.append(video_path.name)
            update_status and update_status(f"❌ Error procesando '{video_path.name}': {e}")

    elapsed = round(time.time() - started_at, 2)

    if cancelled:
        cleanup_ok = True
        if not output_existed_before:
            try:
                shutil.rmtree(output_path)
            except FileNotFoundError:
                pass
            except OSError as exc:
                cleanup_ok = False
                warnings.append(f"No se pudo eliminar completamente la carpeta temporal: {exc}")
        else:
            for generated in created_this_run:
                try:
                    generated.unlink(missing_ok=True)
                except OSError as exc:
                    cleanup_ok = False
                    warnings.append(f"No se pudo eliminar '{generated.name}': {exc}")

        if cleanup_ok:
            update_status and update_status(
                "🛑 Procesamiento cancelado por el usuario. No se generaron imágenes: "
                "los archivos parciales y la carpeta de esta ejecución fueron eliminados. "
                "Seleccione «Preparar nueva extracción» para iniciar un nuevo proceso."
            )
        else:
            update_status and update_status(
                "❌ El procesamiento fue cancelado, pero no fue posible eliminar todos los archivos parciales. "
                "Revise la carpeta de salida antes de iniciar otro proceso."
            )
        remaining = sum(1 for p in created_this_run if p.exists())
        return ProcessingResult(
            status="cancelled",
            videos_found=total_videos,
            videos_attempted=videos_attempted,
            videos_succeeded=0,
            videos_failed=0,
            images_generated=remaining,
            elapsed_seconds=elapsed,
            warnings=warnings,
            output_removed=cleanup_ok and not output_path.exists(),
        )

    bad_names = []
    for image_path, expected in produced_with_expected:
        try:
            if not _exif_datetime_matches(image_path, expected):
                bad_names.append(image_path.name)
        except Exception:
            bad_names.append(image_path.name)

    if produced_with_expected and not bad_names:
        update_status and update_status(
            f"🔍 Verificación final: las {len(produced_with_expected)} imágenes tienen fecha y "
            "subsegundos correctamente asignados."
        )
    elif bad_names:
        preview = ", ".join(bad_names[:5]) + ("…" if len(bad_names) > 5 else "")
        warning = (
            f"{len(bad_names)} de {len(produced_with_expected)} imágenes no coinciden con el "
            f"timestamp esperado ({preview})."
        )
        warnings.append(warning)
        update_status and update_status(f"⚠️ Verificación final: {warning}")

    if failed_videos or bad_names:
        status = "partial" if videos_succeeded else "failed"
    else:
        status = "success"

    return ProcessingResult(
        status=status,
        videos_found=total_videos,
        videos_attempted=videos_attempted,
        videos_succeeded=videos_succeeded,
        videos_failed=len(failed_videos),
        images_generated=len(produced_with_expected),
        elapsed_seconds=elapsed,
        failed_videos=failed_videos,
        warnings=warnings,
    )
