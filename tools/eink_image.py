"""Convert a picture into an NFC Eink image for a specific monochrome panel."""

import argparse
from pathlib import Path

from PIL import Image, ImageOps


# Vendor IDs and logical canvas dimensions from the NFC Eink panel descriptors.
PROFILES = {
    "ws213": (0, "Waveshare 2.13 inch", 250, 122),
    "ws270": (0, "Waveshare 2.7 inch", 264, 176),
    "ws290": (0, "Waveshare 2.9 inch", 296, 128),
    "ws420": (0, "Waveshare 4.2 inch", 300, 400),
    "ws750": (0, "Waveshare 7.5 inch", 480, 800),
    "GDEY0154D67": (1, "GDEY0154D67", 200, 200),
    "GDEY0213B74": (1, "GDEY0213B74", 250, 122),
    "GDEY029T94": (1, "GDEY029T94", 296, 128),
    "GDEY037T03": (1, "GDEY037T03", 416, 240),
}


def convert(image, profile):
    vendor, name, width, height = PROFILES[profile]
    rgba = ImageOps.exif_transpose(image).convert("RGBA")
    background = Image.new("RGBA", rgba.size, "white")
    background.alpha_composite(rgba)
    fitted = ImageOps.pad(background.convert("L"), (width, height), color="white")
    # The controller takes vertical strips, starting at the bottom of each column.
    native = fitted.convert("1").transpose(Image.Transpose.ROTATE_270)
    pixels = native.tobytes()
    stride = (height + 7) // 8
    lines = [
        "Filetype: Flipper NFC Eink screen",
        "Version: 1",
        f"Manufacturer type: {vendor}",
        f"Screen name: {name}",
        f"Width: {width}",
        f"Height: {height}",
        f"Data block size: {stride}",
        f"Data total: {len(pixels)}",
    ]
    for x in range(width):
        block = pixels[x * stride : (x + 1) * stride]
        lines.append(f"Block {x}: {block.hex(' ').upper()}")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".eink":
        parser.error("the output filename must end in .eink")
    with Image.open(args.source) as image:
        args.output.write_bytes(convert(image, args.profile).encode("ascii"))


if __name__ == "__main__":
    main()
