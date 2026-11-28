"""Generate the Flipper's offline amiibo catalogue from a pinned AmiiboAPI snapshot."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import unicodedata


ROOT = Path(__file__).resolve().parents[1]
REVISION = "f1d6da3e5ee184b2973fba42505192584724281e"
BASE_URL = f"https://raw.githubusercontent.com/8bitDream/AmiiboAPI/{REVISION}"
SOURCES = {
    "database/amiibo.json": "cacc7d31f935f43e601fa9f4f957f3f9b74956304206049c1cfadfa3b2e3278c",
    "database/games_info.json": "1433f268e2284e01e3784822057cfcfed5a78489446e6257273b1e709c245a58",
    "LICENSE": "9b56b63c5868ea07cc41314159b614cf689474e5b92bde94f3f32821ff9e05d3",
}
PLATFORMS = ("games3DS", "gamesWiiU", "gamesSwitch", "gamesSwitch2")
PUNCTUATION = str.maketrans({"“": '"', "”": '"', "’": "'", "–": "-", "—": "-"})


def display_text(value, limit):
    # Stock Flipper fonts and its search keyboard use a small Latin character set.
    decomposed = unicodedata.normalize("NFKD", value.translate(PUNCTUATION))
    label = "".join(c for c in decomposed if not unicodedata.combining(c))
    if not label.strip() or not label.isascii() or not label.isprintable() or len(label) > limit:
        raise ValueError(f"Unsupported catalogue label: {value!r}")
    return label


def build_catalog(models, compatibility):
    if models["amiibos"].keys() != compatibility["amiibos"].keys():
        raise ValueError("Model IDs differ between AmiiboAPI datasets")

    games_by_model = {}
    titles = set()
    for model, platforms in compatibility["amiibos"].items():
        model_titles = {
            display_text(game["gameName"], 159)
            for platform in PLATFORMS
            for game in platforms[platform]
        }
        games_by_model[model] = model_titles
        titles.update(model_titles)
    game_list = sorted(titles, key=lambda title: (title.casefold(), title))
    if len(game_list) > 256:
        raise ValueError("Game list exceeds the search bitset")
    game_ids = {title: i for i, title in enumerate(game_list, 1)}

    rows = []
    for source_id, model in models["amiibos"].items():
        if not re.fullmatch(r"0x[0-9a-f]{16}", source_id):
            raise ValueError(f"Invalid catalogue ID: {source_id}")
        model_id = source_id[2:]
        # AmiiboAPI indexes its series and product types by slices of its public product ID.
        name = display_text(model["name"], 127)
        series = display_text(models["amiibo_series"]["0x" + model_id[12:14]], 95)
        game_series = display_text(models["game_series"]["0x" + model_id[:3]], 95)
        kind = display_text(models["types"]["0x" + model_id[6:8]], 31)
        indices = sorted(game_ids[title] for title in games_by_model[source_id])
        games = ",".join(map(str, indices))
        row = "\t".join((model_id, name, series, game_series, kind, games))
        if len(games) > 159 or len(row) + 1 > 512:
            raise ValueError(f"Catalogue record exceeds the device buffer: {source_id}")
        rows.append(((name.casefold(), series.casefold(), model_id), row))
    rows.sort()
    return {
        "catalog.tsv": "".join(row + "\n" for _, row in rows).encode("ascii"),
        "games.tsv": "".join(title + "\n" for title in game_list).encode("ascii"),
    }


def read_source(path, source_dir):
    if source_dir:
        data = (source_dir / path).read_bytes()
    else:
        data = subprocess.check_output(["curl", "--fail", "--silent", "--show-error",
                                        "--location", "--max-time", "60", f"{BASE_URL}/{path}"])
    if hashlib.sha256(data).hexdigest() != SOURCES[path]:
        raise ValueError(f"Source checksum mismatch: {path}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="read from a local AmiiboAPI source tree")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "firmware" / "amiibo")
    args = parser.parse_args()
    artifacts = build_catalog(
        json.loads(read_source("database/amiibo.json", args.source_dir)),
        json.loads(read_source("database/games_info.json", args.source_dir)),
    )
    artifacts["LICENSE.txt"] = read_source("LICENSE", args.source_dir)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for filename, data in artifacts.items():
        (args.output_dir / filename).write_bytes(data)


if __name__ == "__main__":
    main()
