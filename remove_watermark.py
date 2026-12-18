#!/usr/bin/env python3
"""
Remove a bottom-right watermark from every image inside a ZIP file.

- Input : a .zip (folders inside folders are fine)
- Output: a new .zip with the SAME folder structure and file names
- Non-image files are copied unchanged.

Usage:
    pip install opencv-python-headless pillow numpy
    python remove_watermark.py input.zip
    python remove_watermark.py input.zip -o cleaned.zip --width 25 --height 12

Options:
    --width   % of image width  covered by the watermark area (default 25)
    --height  % of image height covered by the watermark area (default 12)
    --mode    gemini = Gemini AI sparkle logo (auto-detects size, exact removal)
              smart = only inpaint the watermark pixels (default, cleaner)
              box   = inpaint the whole rectangle (use if smart misses it)
    --radius  inpainting radius (default 5)

Only use this on images you own or have permission to edit.
"""
import argparse
import io
import os
import sys
import zipfile

import cv2
import numpy as np
from PIL import Image

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff",
              ".gif", ".ico", ".ppm", ".pgm"}

PIL_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".bmp": "BMP",
               ".webp": "WEBP", ".tif": "TIFF", ".tiff": "TIFF", ".gif": "GIF",
               ".ico": "ICO", ".ppm": "PPM", ".pgm": "PPM"}


def build_mask(bgr, w_pct, h_pct, mode):
    h, w = bgr.shape[:2]
    x0 = int(w * (1 - w_pct / 100.0))
    y0 = int(h * (1 - h_pct / 100.0))
    mask = np.zeros((h, w), np.uint8)
    box = np.zeros_like(mask)
    box[y0:h, x0:w] = 255
    if mode == "box":
        return box

    # smart: find thin bright/dark shapes (text, logos) inside the box
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    k = max(5, int(min(h, w) * 0.02) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    top = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
    black = cv2.morphologyEx(gray, cv2.MORPH_BLACKHAT, kernel)
    edge = cv2.Canny(gray, 60, 150)
    edge = cv2.dilate(edge, np.ones((3, 3), np.uint8))
    feat = ((top > 25) | (black > 25) | (edge > 0)).astype(np.uint8) * 255
    mask = cv2.bitwise_and(feat, box)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    mask = cv2.dilate(mask, np.ones((5, 5), np.uint8), iterations=2)
    mask = cv2.bitwise_and(mask, box)

    # nothing useful found -> fall back to the full rectangle
    if mask.sum() / 255 < 0.01 * box.sum() / 255:
        return box
    return mask



_GEMINI = None


def gemini_clean_bgr(bgr, radius):
    """Remove Gemini's visible sparkle (bottom-right). Exact reverse-alpha
    blending via py-gemini-watermark-remover; falls back to inpainting the
    known corner box if that package is not installed."""
    global _GEMINI
    try:
        if _GEMINI is None:
            from gemini_watermark_remover import WatermarkRemover
            _GEMINI = WatermarkRemover()
        return _GEMINI.remove_watermark(bgr)   # auto-detects; no-op if no mark
    except ImportError:
        h, w = bgr.shape[:2]
        size, margin = (96, 64) if (w > 1024 and h > 1024) else (48, 32)
        pad = 6
        x1, y1 = w - margin + pad, h - margin + pad
        x0, y0 = max(0, x1 - size - 2 * pad), max(0, y1 - size - 2 * pad)
        mask = np.zeros((h, w), np.uint8)
        mask[y0:min(h, y1), x0:min(w, x1)] = 255
        return cv2.inpaint(bgr, mask, radius, cv2.INPAINT_TELEA)


def clean_image(img, w_pct, h_pct, mode, radius):
    """img: PIL image -> PIL image with watermark removed."""
    has_alpha = img.mode in ("RGBA", "LA") or "transparency" in img.info
    rgba = img.convert("RGBA") if has_alpha else None
    rgb = np.array(img.convert("RGB"))
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    if mode == "gemini":
        out = gemini_clean_bgr(bgr, radius)
    else:
        mask = build_mask(bgr, w_pct, h_pct, mode)
        out = cv2.inpaint(bgr, mask, radius, cv2.INPAINT_TELEA)
    out = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))

    if has_alpha:
        out = out.convert("RGBA")
        out.putalpha(rgba.getchannel("A"))
    elif img.mode in ("L", "P", "1"):
        out = out.convert("RGB")
    return out


def process_bytes(data, ext, args):
    img = Image.open(io.BytesIO(data))
    fmt = img.format or PIL_FORMATS.get(ext, "PNG")
    exif = img.info.get("exif")
    result = clean_image(img, args.width, args.height, args.mode, args.radius)

    buf = io.BytesIO()
    save_kw = {}
    if fmt == "JPEG":
        result = result.convert("RGB")
        save_kw = {"quality": 95, "subsampling": 0}
        if exif:
            save_kw["exif"] = exif
    elif fmt == "WEBP":
        save_kw = {"quality": 95}
    elif fmt == "GIF":
        result = result.convert("P", palette=Image.ADAPTIVE)
    result.save(buf, format=fmt, **save_kw)
    return buf.getvalue()


def main():
    p = argparse.ArgumentParser(description="Remove bottom-right watermark from images in a ZIP.")
    p.add_argument("zip_path", help="input .zip file")
    p.add_argument("-o", "--output", help="output .zip (default: <name>_clean.zip)")
    p.add_argument("--width", type=float, default=25, help="watermark area width %% (default 25)")
    p.add_argument("--height", type=float, default=12, help="watermark area height %% (default 12)")
    p.add_argument("--mode", choices=["gemini", "smart", "box"], default="smart")
    p.add_argument("--radius", type=int, default=5)
    args = p.parse_args()

    if not zipfile.is_zipfile(args.zip_path):
        sys.exit("Error: input is not a valid zip file.")
    out_path = args.output or os.path.splitext(args.zip_path)[0] + "_clean.zip"

    done = failed = copied = 0
    with zipfile.ZipFile(args.zip_path) as zin, \
         zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            name = info.filename
            if info.is_dir():
                zout.writestr(info, b"")          # keep empty folders
                continue
            if name.startswith("__MACOSX/") or os.path.basename(name).startswith("._"):
                continue
            ext = os.path.splitext(name)[1].lower()
            data = zin.read(info)
            if ext in IMAGE_EXTS:
                try:
                    data = process_bytes(data, ext, args)
                    done += 1
                    print(f"[cleaned] {name}")
                except Exception as e:
                    failed += 1
                    print(f"[failed ] {name}: {e} (copied unchanged)")
            else:
                copied += 1
            zout.writestr(name, data)           # same path => same folder

    print(f"\nDone. cleaned={done}, failed={failed}, other files copied={copied}")
    print(f"Output: {out_path}")


if __name__ == "__main__":
    main()
