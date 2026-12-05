"""Regenerate assets/icon.ico (Windows), assets/icon.icns (macOS) and the
window-icon PNGs (assets/icon-16.png ... icon-256.png) from assets/icon.png,
and the startup splash (assets/splash.png) from assets/team-logo.png.
Run after changing either image:

    .venv/bin/python -m tools.make_icons
"""

from pathlib import Path

from PIL import Image

ASSETS = Path(__file__).resolve().parent.parent / "assets"
WINDOW_SIZES = (16, 32, 64, 256)   # must match reimburse/ui/app.py
SPLASH_SIZE = 340                  # px; small so it loads instantly at startup


def main() -> None:
    src = Image.open(ASSETS / "icon.png").convert("RGBA")
    if src.width != src.height:
        raise SystemExit("icon.png must be square")
    src.save(ASSETS / "icon.ico",
             sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    src.resize((1024, 1024), Image.LANCZOS).save(ASSETS / "icon.icns")
    for s in WINDOW_SIZES:
        src.resize((s, s), Image.LANCZOS).save(ASSETS / f"icon-{s}.png", optimize=True)
    logo = Image.open(ASSETS / "team-logo.png").convert("RGB")
    logo.thumbnail((SPLASH_SIZE, SPLASH_SIZE), Image.LANCZOS)
    logo.save(ASSETS / "splash.png", optimize=True)
    print("wrote icon.ico, icon.icns, icon-*.png and splash.png")


if __name__ == "__main__":
    main()
