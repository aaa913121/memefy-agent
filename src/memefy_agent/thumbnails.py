"""Mobile-friendly thumbnail derivative generator (Pillow optional, sips fallback)."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import secrets
import shutil
import subprocess
import sys

from memefy_agent.image_info import read_image_dimensions

DEFAULT_THUMB_DIR = Path.home() / ".memefy" / "thumbs"
DEFAULT_THUMB_MAX_WIDTH = 480
DEFAULT_THUMB_TARGET_BYTES = 150 * 1024


@dataclass(frozen=True)
class ThumbnailResult:
    """Result of generating or reusing a mobile thumbnail derivative."""

    path: str
    width: int | None
    height: int | None
    size_bytes: int
    is_thumbnail: bool
    original_path: str


def _needs_4_3_crop(width: int, height: int) -> bool:
    return width > 0 and height > 0 and height > round(width * 0.8)


def _generate_with_pillow(
    src: Path,
    dest: Path,
    *,
    max_width: int,
    target_max_bytes: int,
    crop_to_4_3: bool,
) -> bool:
    try:
        from PIL import Image  # type: ignore[import-not-found]
    except ImportError:
        return False

    try:
        with Image.open(src) as img:
            is_animated = bool(getattr(img, "is_animated", False)) and getattr(
                img, "n_frames", 1
            ) > 1
            resample = getattr(
                getattr(Image, "Resampling", Image), "LANCZOS", Image.BICUBIC
            )

            if is_animated:
                for scale in (1.0, 0.8, 0.65):
                    target_w = max(96, int(min(img.width, max_width) * scale))
                    target_h = max(72, round(img.height * (target_w / max(1, img.width))))
                    frames = []
                    durations = []
                    for frame_idx in range(img.n_frames):
                        img.seek(frame_idx)
                        frame = img.convert("RGBA").resize((target_w, target_h), resample)
                        frames.append(frame.convert("P", palette=Image.Palette.ADAPTIVE))
                        durations.append(int(img.info.get("duration", 100)))
                    tmp = dest.parent / f".tmp-{secrets.token_hex(4)}.gif"
                    try:
                        frames[0].save(
                            tmp,
                            format="GIF",
                            save_all=True,
                            append_images=frames[1:],
                            optimize=True,
                            duration=durations,
                            loop=int(img.info.get("loop", 0)),
                        )
                        if tmp.stat().st_size <= target_max_bytes or scale == 0.65:
                            tmp.replace(dest)
                            return True
                    finally:
                        if tmp.exists():
                            try:
                                tmp.unlink()
                            except OSError:
                                pass
                return False

            work = img.convert("RGB")
            w, h = work.size
            if crop_to_4_3 and _needs_4_3_crop(w, h):
                target_h = max(1, round(w * 3 / 4))
                top = max(0, (h - target_h) // 2)
                work = work.crop((0, top, w, top + target_h))
                w, h = work.size
            if w > max_width:
                new_h = max(1, round(h * (max_width / w)))
                work = work.resize((max_width, new_h), resample)

            for quality in (82, 72, 62, 52, 42):
                tmp = dest.parent / f".tmp-{secrets.token_hex(4)}.jpg"
                try:
                    work.save(
                        tmp,
                        format="JPEG",
                        quality=quality,
                        optimize=True,
                        progressive=True,
                    )
                    if tmp.stat().st_size <= target_max_bytes or quality == 42:
                        tmp.replace(dest)
                        return True
                finally:
                    if tmp.exists():
                        try:
                            tmp.unlink()
                        except OSError:
                            pass
    except Exception:
        return False
    return False


def _generate_with_sips(
    src: Path,
    dest: Path,
    *,
    max_width: int,
    crop_to_4_3: bool,
) -> bool:
    if sys.platform != "darwin" or src.suffix.lower() == ".gif":
        return False
    sips = shutil.which("sips")
    if not sips:
        return False

    tmp = dest.parent / f".tmp-{secrets.token_hex(4)}.jpg"
    try:
        res = subprocess.run(
            [
                sips,
                "--resampleWidth",
                str(max_width),
                "-s",
                "format",
                "jpeg",
                "-s",
                "formatOptions",
                "75",
                str(src),
                "--out",
                str(tmp),
            ],
            capture_output=True,
            check=False,
        )
        if res.returncode != 0 or not tmp.is_file():
            return False
        if crop_to_4_3:
            dims = read_image_dimensions(tmp)
            if dims is not None and _needs_4_3_crop(dims[0], dims[1]):
                target_h = max(1, round(dims[0] * 3 / 4))
                subprocess.run(
                    [sips, "-c", str(target_h), str(dims[0]), str(tmp)],
                    capture_output=True,
                    check=False,
                )
        tmp.replace(dest)
        return True
    except OSError:
        return False
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def create_thumbnail_derivative(
    image_path: Path | str,
    *,
    thumb_dir: Path | str | None = None,
    max_width: int = DEFAULT_THUMB_MAX_WIDTH,
    target_max_bytes: int = DEFAULT_THUMB_TARGET_BYTES,
    crop_to_4_3: bool = False,
) -> ThumbnailResult:
    """Create or reuse a compact thumbnail derivative without modifying the original."""
    src = Path(image_path).expanduser().resolve()
    orig_dims = read_image_dimensions(src)
    try:
        orig_size = src.stat().st_size
        orig_mtime_ns = src.stat().st_mtime_ns
    except OSError:
        return ThumbnailResult(
            path=str(src),
            width=orig_dims[0] if orig_dims else None,
            height=orig_dims[1] if orig_dims else None,
            size_bytes=0,
            is_thumbnail=False,
            original_path=str(src),
        )

    orig_w, orig_h = orig_dims if orig_dims else (None, None)
    already_compact = (
        orig_w is not None
        and orig_h is not None
        and orig_w <= max_width
        and orig_size <= target_max_bytes
        and not (crop_to_4_3 and _needs_4_3_crop(orig_w, orig_h))
    )
    if already_compact:
        return ThumbnailResult(
            path=str(src),
            width=orig_w,
            height=orig_h,
            size_bytes=orig_size,
            is_thumbnail=False,
            original_path=str(src),
        )

    out_dir = Path(thumb_dir).expanduser() if thumb_dir is not None else DEFAULT_THUMB_DIR
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        return ThumbnailResult(
            path=str(src),
            width=orig_w,
            height=orig_h,
            size_bytes=orig_size,
            is_thumbnail=False,
            original_path=str(src),
        )

    key_raw = f"{src}|{orig_mtime_ns}|{orig_size}|{max_width}|{target_max_bytes}|{int(crop_to_4_3)}"
    digest = hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:16]
    ext = ".gif" if src.suffix.lower() == ".gif" else ".jpg"
    dest = out_dir / f"thumb-{digest}{ext}"

    if not dest.is_file():
        created = _generate_with_pillow(
            src,
            dest,
            max_width=max_width,
            target_max_bytes=target_max_bytes,
            crop_to_4_3=crop_to_4_3,
        )
        if not created:
            created = _generate_with_sips(
                src,
                dest,
                max_width=max_width,
                crop_to_4_3=crop_to_4_3,
            )
        if not created or not dest.is_file():
            return ThumbnailResult(
                path=str(src),
                width=orig_w,
                height=orig_h,
                size_bytes=orig_size,
                is_thumbnail=False,
                original_path=str(src),
            )

    thumb_dims = read_image_dimensions(dest)
    try:
        thumb_size = dest.stat().st_size
    except OSError:
        thumb_size = orig_size
    return ThumbnailResult(
        path=str(dest.resolve()),
        width=thumb_dims[0] if thumb_dims else orig_w,
        height=thumb_dims[1] if thumb_dims else orig_h,
        size_bytes=thumb_size,
        is_thumbnail=True,
        original_path=str(src),
    )
