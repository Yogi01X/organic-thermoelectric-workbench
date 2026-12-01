"""Render the README replay from approved Workbench screenshots (requires Pillow)."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "guide"
OUTPUT = ROOT / "docs" / "workbench-tour.gif"
WIDTH, HEIGHT = 1000, 715
PANEL = (20, 74, 980, 674)
BG = "#0b1220"
INK = "#e9f1fc"
MUTED = "#b7c7db"
ACCENT = "#7dd3fc"
TARGET = "#facc60"
CHAPTER_CAPTIONS = {
    "source-library": "Register a paper or supplement and keep its source identity.",
    "polymer-registry": "Find a polymer and inspect its sample conditions and source evidence.",
    "structure-registry": "Inspect a repeat unit, its SMILES, source type and review state.",
    "property-matrix": "Filter the conductivity–Seebeck plot by material.",
}
FILTERED_CAPTION = "DPP filter applied. 36 of 226 pairs, with source links retained."


def annotated_frame(
    screenshot: Image.Image,
    title: str,
    caption: str,
    chapter: int,
    count: int,
    target: dict[str, float],
    progress: float,
) -> Image.Image:
    frame = Image.new("RGB", (WIDTH, HEIGHT), BG)
    left, top, right, bottom = PANEL
    width, height = right - left, bottom - top
    frame.paste(screenshot, (left, top))
    draw = ImageDraw.Draw(frame)
    draw.rectangle(PANEL, outline="#425774", width=1)
    draw.text((left, 15), "WORKBENCH TOUR", font=ImageFont.load_default(size=13), fill=ACCENT)
    draw.text((left, 33), title, font=ImageFont.load_default(size=27), fill=INK)
    draw.text((right, 18), f"{chapter} / {count}", font=ImageFont.load_default(size=16),
              fill=INK, anchor="ra")
    for index in range(count):
        x = right - (count - index) * 21 + 3
        color = ACCENT if index + 1 == chapter else "#33445d"
        draw.rounded_rectangle((x, 43, x + 16, 47), radius=2, fill=color)
    draw.text((left, 687), caption, font=ImageFont.load_default(size=16), fill=MUTED)

    px = left + width * target["x"] / 100
    py = top + height * target["y"] / 100
    dx = width * target["width"] / 200
    dy = height * target["height"] / 200
    if progress >= 0.65:
        draw.rounded_rectangle((px - dx, py - dy, px + dx, py + dy),
                               radius=6, outline=TARGET, width=3)

    eased = progress * progress * (3 - 2 * progress)
    start_x, start_y = left + width * 0.84, top + height * 0.75
    x = round(start_x + (px - start_x) * eased)
    y = round(start_y + (py - start_y) * eased)
    if progress == 1:
        draw.ellipse((x - 9, y - 9, x + 9, y + 9), outline=TARGET, width=2)
    draw.polygon(
        [(x, y), (x + 4, y + 24), (x + 11, y + 17), (x + 18, y + 25),
         (x + 22, y + 22), (x + 15, y + 14), (x + 24, y + 12)],
        fill="#ffffff", outline=BG, width=2,
    )
    return frame


def read_screenshot(filename: str) -> Image.Image:
    with Image.open(GUIDE / filename) as image:
        return image.convert("RGB").resize((PANEL[2] - PANEL[0], PANEL[3] - PANEL[1]), Image.Resampling.LANCZOS)


def main() -> None:
    scenes = json.loads((GUIDE / "scenes.json").read_text(encoding="utf-8"))["scenes"]
    frames: list[Image.Image] = []
    durations: list[int] = []
    palette_samples: list[Image.Image] = []
    for chapter, scene in enumerate(scenes, start=1):
        before = read_screenshot(scene.get("before_image", scene["image"]))
        for step in range(8):
            frames.append(annotated_frame(
                before, scene["title"], CHAPTER_CAPTIONS[scene["id"]], chapter, len(scenes),
                scene["target"], step / 7,
            ))
            durations.append(120 if step < 7 else (800 if "before_image" in scene else 2100))
        palette_samples.append(frames[-1])
        if "before_image" in scene:
            frames.append(annotated_frame(
                read_screenshot(scene["image"]), scene["title"], FILTERED_CAPTION,
                chapter, len(scenes), scene["target"], 1,
            ))
            durations.append(2600)
            palette_samples.append(frames[-1])

    # One palette keeps the background and labels stable as the cursor moves.
    sample = Image.new("RGB", (WIDTH // 2, (HEIGHT // 2) * len(palette_samples)))
    for index, frame in enumerate(palette_samples):
        sample.paste(frame.resize((WIDTH // 2, HEIGHT // 2)), (0, index * (HEIGHT // 2)))
    palette = sample.quantize(colors=256)
    gif_frames = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    gif_frames[0].save(OUTPUT, save_all=True, append_images=gif_frames[1:],
                       duration=durations, loop=0, disposal=1, optimize=True)
    print(f"{OUTPUT.relative_to(ROOT)} · {len(frames)} frames · {sum(durations) / 1000:.1f} s")


if __name__ == "__main__":
    main()
