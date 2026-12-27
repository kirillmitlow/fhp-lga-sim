#!/usr/bin/env python3
"""Визуализация результатов fhp-lga-sim (PPM / grid.bin) в PNG и GIF без внешних Python-зависимостей."""

from __future__ import annotations

import argparse
import math
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from typing import List, Tuple

RGB = Tuple[int, int, int]


def write_png(path: Path, width: int, height: int, rgb_bytes: bytes) -> None:
    """Сохраняет 24-битный RGB-буфер в формат PNG средствами stdlib."""
    if len(rgb_bytes) != width * height * 3:
        raise ValueError("Некорректный размер RGB-буфера")

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    stride = width * 3
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter type 0 (None)
        start = y * stride
        raw.extend(rgb_bytes[start : start + stride])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
    png += chunk(b"IEND", b"")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def _read_ppm_tokens(data: bytes) -> Tuple[str, int, int, int, int]:
    """Парсит заголовок PPM (P3/P6), пропуская комментарии '#...'."""
    n = len(data)
    pos = 0
    tokens: List[bytes] = []

    while len(tokens) < 4:
        while pos < n and data[pos : pos + 1].isspace():
            pos += 1
        if pos >= n:
            raise ValueError("Неожиданный конец заголовка PPM")
        if data[pos : pos + 1] == b"#":
            while pos < n and data[pos : pos + 1] != b"\n":
                pos += 1
            continue
        start = pos
        while pos < n and not data[pos : pos + 1].isspace() and data[pos : pos + 1] != b"#":
            pos += 1
        tokens.append(data[start:pos])

    magic = tokens[0].decode("ascii")
    width = int(tokens[1])
    height = int(tokens[2])
    maxval = int(tokens[3])
    return magic, width, height, maxval, pos


def read_ppm(path: Path) -> Tuple[int, int, bytes]:
    """Читает PPM (P3 или P6) и возвращает (width, height, rgb_bytes)."""
    data = path.read_bytes()
    magic, width, height, maxval, pos = _read_ppm_tokens(data)
    if maxval <= 0:
        raise ValueError(f"Некорректный maxval={maxval} в {path}")

    scale = 255.0 / maxval
    expected = width * height * 3

    if magic == "P3":
        # Удаляем возможные комментарии в теле P3
        body_lines = []
        for line in data[pos:].decode("ascii", errors="replace").splitlines():
            hash_idx = line.find("#")
            if hash_idx >= 0:
                line = line[:hash_idx]
            body_lines.append(line)
        vals = [int(v) for v in " ".join(body_lines).split()]
        if len(vals) != expected:
            raise ValueError(f"Ожидалось {expected} значений в {path}, получено {len(vals)}")
        if maxval == 255:
            rgb = bytes(max(0, min(255, v)) for v in vals)
        else:
            rgb = bytes(max(0, min(255, int(round(v * scale)))) for v in vals)
        return width, height, rgb

    if magic == "P6":
        if pos < len(data) and data[pos : pos + 1].isspace():
            pos += 1
        raw = data[pos : pos + expected]
        if len(raw) != expected:
            raise ValueError(f"Неожиданный конец бинарных данных в {path}")
        if maxval == 255:
            return width, height, raw
        return width, height, bytes(max(0, min(255, int(round(b * scale)))) for b in raw)

    raise ValueError(f"Неподдерживаемый формат PPM '{magic}' в {path}")


def scale_rgb(width: int, height: int, rgb: bytes, scale: int) -> Tuple[int, int, bytes]:
    """Увеличивает RGB-изображение методом ближайшего соседа."""
    if scale <= 1:
        return width, height, rgb
    nw, nh = width * scale, height * scale
    out = bytearray(nw * nh * 3)
    row_stride = width * 3
    out_row_stride = nw * 3

    for y in range(height):
        src_row = y * row_stride
        row_buf = bytearray(out_row_stride)
        for x in range(width):
            p = src_row + x * 3
            pixel = rgb[p : p + 3]
            dst = x * scale * 3
            for s in range(scale):
                row_buf[dst + s * 3 : dst + (s + 1) * 3] = pixel
        for sy in range(scale):
            dy = (y * scale + sy) * out_row_stride
            out[dy : dy + out_row_stride] = row_buf

    return nw, nh, bytes(out)


def read_result_meta(sim_dir: Path) -> dict:
    """Читает метаданные из result.txt (формат ключ=значение)."""
    meta = {}
    path = sim_dir / "result.txt"
    if not path.is_file():
        return meta
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            meta[k.strip()] = v.strip()
    return meta


def parse_ppm_density_grid(
    width: int, height: int, rgb: bytes
) -> Tuple[List[float], List[bool]]:
    """Восстанавливает относительную плотность (0..1) и маску препятствий из PPM-кадра."""
    n = width * height
    dens = [0.0] * n
    obs = [False] * n
    for i in range(n):
        r = rgb[i * 3]
        g = rgb[i * 3 + 1]
        b = rgb[i * 3 + 2]
        if r < 40 and g < 40 and b < 45:
            obs[i] = True
            dens[i] = 0.0
        elif r >= 245 and g >= 245:
            dens[i] = 0.0
        else:
            # Оценка интенсивности синего канала из save_ppm
            p_est = (248.0 - r) / 35.0
            dens[i] = max(0.0, min(7.0, p_est))
    return dens, obs


def box_smooth_masked(
    grid: List[float], obs: List[bool], width: int, height: int, radius: int
) -> List[float]:
    """Сглаживает скалярное поле по окну (2r+1)x(2r+1), игнорируя клетки препятствий."""
    if radius <= 0:
        return list(grid)
    out = [0.0] * (width * height)
    for y in range(height):
        y0 = max(0, y - radius)
        y1 = min(height - 1, y + radius)
        for x in range(width):
            idx = y * width + x
            if obs[idx]:
                out[idx] = 0.0
                continue
            x0 = max(0, x - radius)
            x1 = min(width - 1, x + radius)
            acc = 0.0
            cnt = 0
            for yy in range(y0, y1 + 1):
                row = yy * width
                for xx in range(x0, x1 + 1):
                    j = row + xx
                    if not obs[j]:
                        acc += grid[j]
                        cnt += 1
            out[idx] = acc / cnt if cnt > 0 else 0.0
    return out


def colormap_wake(t: float) -> RGB:
    """Перцептивно читаемая палитра от глубокого синего к тёплому жёлто-оранжевому."""
    t = max(0.0, min(1.0, t))
    stops = [
        (0.00, (18, 38, 88)),
        (0.25, (32, 102, 162)),
        (0.50, (70, 174, 178)),
        (0.75, (230, 210, 118)),
        (1.00, (214, 78, 42)),
    ]
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t0 <= t <= t1:
            u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            return (
                int(round(c0[0] + (c1[0] - c0[0]) * u)),
                int(round(c0[1] + (c1[1] - c0[1]) * u)),
                int(round(c0[2] + (c1[2] - c0[2]) * u)),
            )
    return stops[-1][1]


def compute_mean_field(
    sim_dir: Path, tail_fraction: float, smooth_radius: int
) -> Tuple[int, int, List[float], List[bool], dict]:
    """Считает усреднённую по времени и сглаженную карту плотности по серии PPM."""
    ppm_files = sorted(sim_dir.glob("frame_*.ppm"))
    if not ppm_files:
        raise FileNotFoundError(f"В '{sim_dir}' не найдены файлы frame_*.ppm")

    start_idx = int(len(ppm_files) * (1.0 - max(0.05, min(1.0, tail_fraction))))
    selected = ppm_files[start_idx:]

    width = height = 0
    acc: List[float] = []
    obs_ref: List[bool] = []

    for path in selected:
        w, h, rgb = read_ppm(path)
        if width == 0:
            width, height = w, h
            acc = [0.0] * (w * h)
        elif (w, h) != (width, height):
            raise ValueError(f"Размеры кадра {path} ({w}x{h}) не совпадают с {width}x{height}")
        dens, obs = parse_ppm_density_grid(w, h, rgb)
        obs_ref = obs
        for i in range(w * h):
            acc[i] += dens[i]

    inv = 1.0 / len(selected)
    mean = [v * inv for v in acc]
    smoothed = box_smooth_masked(mean, obs_ref, width, height, smooth_radius)
    meta = read_result_meta(sim_dir)
    meta["frames_used"] = str(len(selected))
    meta["frames_total"] = str(len(ppm_files))
    return width, height, smoothed, obs_ref, meta


def render_scalar_panel(
    width: int,
    height: int,
    field: List[float],
    obs: List[bool],
    vmin: float,
    vmax: float,
    scale: int,
) -> Tuple[int, int, bytes]:
    """Рендерит скалярное поле в RGB-панель с выделенным препятствием."""
    span = vmax - vmin if vmax > vmin else 1.0
    raw = bytearray(width * height * 3)
    for i in range(width * height):
        p = i * 3
        if obs[i]:
            raw[p : p + 3] = b"\x18\x1c\x22"
        else:
            t = (field[i] - vmin) / span
            r, g, b = colormap_wake(t)
            raw[p] = r
            raw[p + 1] = g
            raw[p + 2] = b
    return scale_rgb(width, height, bytes(raw), scale)


def draw_colorbar(height: int, width: int = 18) -> bytes:
    """Вертикальная цветовая шкала (от максимума сверху к минимуму снизу)."""
    buf = bytearray(width * height * 3)
    for y in range(height):
        t = 1.0 - (y / max(1, height - 1))
        r, g, b = colormap_wake(t)
        for x in range(width):
            p = (y * width + x) * 3
            if x == 0 or x == width - 1 or y == 0 or y == height - 1:
                buf[p : p + 3] = b"\x33\x41\x55"
            else:
                buf[p] = r
                buf[p + 1] = g
                buf[p + 2] = b
    return bytes(buf)


def hstack_with_gap(
    left: Tuple[int, int, bytes], right: Tuple[int, int, bytes], gap: int, bg: RGB = (244, 246, 250)
) -> Tuple[int, int, bytes]:
    lw, lh, lbuf = left
    rw, rh, rbuf = right
    h = max(lh, rh)
    w = lw + gap + rw
    out = bytearray(bytes(bg) * (w * h))
    for y in range(lh):
        dst = y * w * 3
        src = y * lw * 3
        out[dst : dst + lw * 3] = lbuf[src : src + lw * 3]
    for y in range(rh):
        dst = (y * w + lw + gap) * 3
        src = y * rw * 3
        out[dst : dst + rw * 3] = rbuf[src : src + rw * 3]
    return w, h, bytes(out)


def vstack_with_gap(
    top: Tuple[int, int, bytes], bottom: Tuple[int, int, bytes], gap: int, bg: RGB = (244, 246, 250)
) -> Tuple[int, int, bytes]:
    tw, th, tbuf = top
    bw, bh, bbuf = bottom
    w = max(tw, bw)
    h = th + gap + bh
    out = bytearray(bytes(bg) * (w * h))
    for y in range(th):
        dst = y * w * 3
        src = y * tw * 3
        out[dst : dst + tw * 3] = tbuf[src : src + tw * 3]
    for y in range(bh):
        dst = ((th + gap) + y) * w * 3
        src = y * bw * 3
        out[dst : dst + bw * 3] = bbuf[src : src + bw * 3]
    return w, h, bytes(out)


def add_margin(img: Tuple[int, int, bytes], pad: int, bg: RGB = (244, 246, 250)) -> Tuple[int, int, bytes]:
    iw, ih, ibuf = img
    w = iw + 2 * pad
    h = ih + 2 * pad
    out = bytearray(bytes(bg) * (w * h))
    for y in range(ih):
        dst = ((y + pad) * w + pad) * 3
        src = y * iw * 3
        out[dst : dst + iw * 3] = ibuf[src : src + iw * 3]
    return w, h, bytes(out)


def build_gif_ffmpeg(frame_dir: Path, gif_path: Path, fps: int) -> bool:
    """Собирает GIF из frame_*.png с помощью ffmpeg и адаптивной палитры."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("[WARN] ffmpeg не найден — GIF не создан.", file=sys.stderr)
        return False

    gif_path.parent.mkdir(parents=True, exist_ok=True)
    pattern = str(frame_dir / "frame_%04d.png")
    vf = (
        f"fps={fps},split[s0][s1];"
        "[s0]palettegen=max_colors=128:stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=bayer:bayer_scale=3"
    )
    cmd = [
        ffmpeg,
        "-y",
        "-loglevel",
        "error",
        "-framerate",
        str(fps),
        "-i",
        pattern,
        "-vf",
        vf,
        "-loop",
        "0",
        str(gif_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[WARN] Ошибка ffmpeg при создании GIF: {res.stderr.strip()}", file=sys.stderr)
        return False
    return True


def make_comparison_png(
    dir_a: Path,
    dir_b: Path,
    out_path: Path,
    scale: int,
    tail_fraction: float,
    smooth_radius: int,
) -> Tuple[dict, dict]:
    """Строит сравнительный PNG для двух запусков с единой цветовой шкалой."""
    wa, ha, fa, oa, ma = compute_mean_field(dir_a, tail_fraction, smooth_radius)
    wb, hb, fb, ob, mb = compute_mean_field(dir_b, tail_fraction, smooth_radius)

    vals = [fa[i] for i in range(len(fa)) if not oa[i]] + [fb[i] for i in range(len(fb)) if not ob[i]]
    vals.sort()
    vmin = vals[int(len(vals) * 0.02)] if vals else 0.0
    vmax = vals[int(len(vals) * 0.98)] if vals else 1.0

    panel_a = render_scalar_panel(wa, ha, fa, oa, vmin, vmax, scale)
    panel_b = render_scalar_panel(wb, hb, fb, ob, vmin, vmax, scale)
    stacked = vstack_with_gap(panel_a, panel_b, gap=14)
    cbar = (20, stacked[1], draw_colorbar(stacked[1], width=20))
    combined = add_margin(hstack_with_gap(stacked, cbar, gap=14), pad=16)
    write_png(out_path, combined[0], combined[1], combined[2])
    ma["vmin"] = f"{vmin:.4f}"
    ma["vmax"] = f"{vmax:.4f}"
    mb["vmin"] = f"{vmin:.4f}"
    mb["vmax"] = f"{vmax:.4f}"
    return ma, mb


def cmd_convert(args: argparse.Namespace) -> int:
    in_dir = Path(args.input)
    out_dir = Path(args.output)
    ppm_files = sorted(in_dir.glob("frame_*.ppm"))
    if not ppm_files:
        print(f"Ошибка: в '{in_dir}' не найдены frame_*.ppm", file=sys.stderr)
        return 1

    out_dir.mkdir(parents=True, exist_ok=True)
    for ppm in ppm_files:
        w, h, rgb = read_ppm(ppm)
        sw, sh, srgb = scale_rgb(w, h, rgb, args.scale)
        png_path = out_dir / (ppm.stem + ".png")
        write_png(png_path, sw, sh, srgb)

    print(f"Сконвертировано кадров: {len(ppm_files)} -> {out_dir}")

    if args.summary:
        w, h, field, obs, meta = compute_mean_field(in_dir, args.tail_fraction, args.smooth)
        vals = sorted(field[i] for i in range(len(field)) if not obs[i])
        vmin = vals[int(len(vals) * 0.02)] if vals else 0.0
        vmax = vals[int(len(vals) * 0.98)] if vals else 1.0
        panel = render_scalar_panel(w, h, field, obs, vmin, vmax, args.scale)
        cbar = (20, panel[1], draw_colorbar(panel[1], width=20))
        combined = add_margin(hstack_with_gap(panel, cbar, gap=12), pad=14)
        summary_path = Path(args.summary)
        write_png(summary_path, combined[0], combined[1], combined[2])
        print(
            f"Сохранена усреднённая карта плотности: {summary_path} "
            f"(кадров: {meta['frames_used']}/{meta['frames_total']}, диапазон: {vmin:.3f}..{vmax:.3f})"
        )

    if args.gif:
        gif_path = Path(args.gif)
        ok = build_gif_ffmpeg(out_dir, gif_path, args.fps)
        if ok:
            print(f"Собран GIF: {gif_path}")
        else:
            return 1

    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    dir_a = Path(args.dir_a)
    dir_b = Path(args.dir_b)
    out_path = Path(args.out)
    ma, mb = make_comparison_png(dir_a, dir_b, out_path, args.scale, args.tail_fraction, args.smooth)
    print(
        f"Сравнение сохранено: {out_path} | "
        f"A: d={ma.get('diameter', '?')}, avg_rho={ma.get('avg_rho', '?')} | "
        f"B: d={mb.get('diameter', '?')}, avg_rho={mb.get('avg_rho', '?')} | "
        f"шкала: {ma['vmin']}..{ma['vmax']}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Визуализация кадров PPM и полей плотности fhp-lga-sim в PNG/GIF."
    )
    parser.add_argument("--input", help="Директория с кадрами frame_*.ppm")
    parser.add_argument("--output", help="Директория для сохранения PNG-кадров")
    parser.add_argument("--gif", help="Путь для сохранения GIF-анимации (требуется ffmpeg)")
    parser.add_argument("--summary", help="Путь для сохранения усреднённой карты плотности (PNG)")
    parser.add_argument("--scale", type=int, default=3, help="Коэффициент увеличения (по умолчанию: 3)")
    parser.add_argument("--fps", type=int, default=10, help="Кадров в секунду для GIF (по умолчанию: 10)")
    parser.add_argument("--smooth", type=int, default=3, help="Радиус пространственного сглаживания (по умолчанию: 3)")
    parser.add_argument(
        "--tail-fraction",
        type=float,
        default=0.5,
        help="Доля последних кадров для усреднённой карты плотности (0..1, по умолчанию: 0.5)",
    )
    parser.add_argument(
        "--compare",
        nargs=2,
        metavar=("DIR_A", "DIR_B"),
        help="Сравнить усреднённые карты плотности двух запусков в одном PNG (укажите --out)",
    )
    parser.add_argument("--out", help="Путь выходного PNG для режима --compare")

    args = parser.parse_args()

    if args.compare:
        if not args.out:
            parser.error("Для --compare необходимо указать --out")
        args.dir_a, args.dir_b = args.compare
        return cmd_compare(args)

    if not args.input or not args.output:
        parser.error("Укажите --input и --output (либо используйте --compare DIR_A DIR_B --out FILE)")

    return cmd_convert(args)


if __name__ == "__main__":
    raise SystemExit(main())
