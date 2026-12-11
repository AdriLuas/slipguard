"""Assemble the demo video (<=3 min) from real app screenshots.

Usage: python3 demo/make_video.py   (needs Pillow + ffmpeg; demo tooling only)
Output: demo/demo-video.mp4 (1280x720, H.264, silent slideshow with captions).
Captions are qualitative so they stay true as live numbers move; the numbers
on screen are the real screenshots.
"""
import glob
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 720
FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def font(size):
    for p in FONT_PATHS:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def wrap(draw, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=fnt) <= max_w:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def card(title_lines, sub_lines, accent=(20, 241, 149)):
    img = Image.new("RGB", (W, H), (11, 14, 20))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 10], fill=accent)
    d.rectangle([0, H - 10, W, H], fill=accent)
    y = 200
    for line in title_lines:
        f = font(56)
        d.text(((W - d.textlength(line, font=f)) / 2, y), line, font=f, fill=(232, 236, 243))
        y += 74
    y += 18
    for line in sub_lines:
        f = font(28)
        d.text(((W - d.textlength(line, font=f)) / 2, y), line, font=f, fill=(147, 160, 181))
        y += 44
    return img


def caption(img, text):
    d = ImageDraw.Draw(img, "RGBA")
    f = font(30)
    lines = wrap(d, text, f, W - 80)
    bar_h = len(lines) * 42 + 28
    d.rectangle([0, H - bar_h, W, H], fill=(0, 0, 0, 190))
    y = H - bar_h + 14
    for line in lines:
        d.text((40, y), line, font=f, fill=(255, 255, 255))
        y += 42
    return img


def crop_frame(src, y0, out, cap):
    img = Image.open(src).convert("RGB")
    if img.width != W:
        img = img.resize((W, int(img.height * W / img.width)))
    y0 = max(0, min(y0, max(0, img.height - H)))
    img = img.crop((0, y0, W, min(y0 + H, img.height)))
    if img.height < H:
        pad = Image.new("RGB", (W, H), (11, 14, 20))
        pad.paste(img, (0, 0))
        img = pad
    caption(img, cap)
    img.save(out)


def slices(path):
    """Evenly spaced y offsets covering a full-page screenshot."""
    img = Image.open(path)
    h = int(img.height * W / img.width) if img.width != W else img.height
    if h <= H:
        return [0]
    n = max(2, round(h / 620))
    return [round(i * (h - H) / (n - 1)) for i in range(n)]


def main():
    tmp = os.path.join(HERE, "frames")
    os.makedirs(tmp, exist_ok=True)
    for f in glob.glob(os.path.join(tmp, "*.png")):
        os.remove(f)
    shots = []

    def add(img, secs, name):
        p = os.path.join(tmp, name)
        img.save(p)
        shots.append((p, secs))

    add(card(["SlipGuard", "Solana DEX Exit & Position Planner"],
             ["Long Tail Hackathon (CoinGecko API x Superteam Solana)",
              "Trading & Financial Markets track",
              "Before you enter, know what it costs to leave."]),
        7, "00-title.png")

    p = os.path.join(tmp, "01-landing.png")
    crop_frame(os.path.join(HERE, "01-landing.png"), 0, p,
               "Enter a ticker or Solana mint, your position size, and your slippage budget. No wallet, no sign-up.")
    shots.append((p, 8))

    bonk_caps = [
        "Live example: BONK, $10K position, 2% slippage budget. The verdict comes first.",
        "Exit cost at $1K / $10K / $100K: deepest pool vs splitting across all pools.",
        "Maximum safe size for 1%, 2% and 5% budgets — size the entry by the exit.",
        "Risk flags with evidence: concentration, reserve vs market cap, budget breaches.",
        "The actual Solana pools behind the numbers, plus every assumption stated.",
    ]
    for i, y in enumerate(slices(os.path.join(HERE, "02-bonk-exit-plan.png"))):
        p = os.path.join(tmp, f"02-bonk-{i}.png")
        crop_frame(os.path.join(HERE, "02-bonk-exit-plan.png"), y, p,
                   bonk_caps[min(i, len(bonk_caps) - 1)])
        shots.append((p, 8))

    sol_caps = [
        "Contrast: SOL at $100K. Deep reserve, cheap exit — the same math, opposite answer.",
        "Decision log: every check saved with inputs, sources and verdict. Export JSON or CSV.",
    ]
    for i, y in enumerate(slices(os.path.join(HERE, "03-sol-exit-plan.png"))[:3]):
        p = os.path.join(tmp, f"03-sol-{i}.png")
        crop_frame(os.path.join(HERE, "03-sol-exit-plan.png"), y, p,
                   sol_caps[min(i, len(sol_caps) - 1)])
        shots.append((p, 8))

    add(card(["Run it yourself: ./run.sh", "http://localhost:8001"],
             ["Stdlib Python only — no install, no build step, works without an API key",
              "Estimates with stated assumptions. Not financial advice."]),
        7, "99-end.png")

    lst = os.path.join(tmp, "list.txt")
    with open(lst, "w") as f:
        for p, secs in shots:
            f.write(f"file '{p}'\nduration {secs}\n")
        f.write(f"file '{shots[-1][0]}'\n")
    out = os.path.join(HERE, "demo-video.mp4")
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst,
        "-vf", "scale=1280:720,format=yuv420p", "-c:v", "libx264",
        "-r", "30", "-pix_fmt", "yuv420p", out,
    ], check=True, capture_output=True)
    print(f"demo-video.mp4 written ({sum(s for _, s in shots)}s, {len(shots)} shots, "
          f"{os.path.getsize(out)} bytes)")


if __name__ == "__main__":
    main()
