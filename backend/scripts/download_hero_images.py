"""
Download Hero Images from MLBB Stats API

Downloads all hero head (portrait) and smallmap (semi-body) images
and saves them locally for use in the frontend.
"""

import os
import json
import shutil
import subprocess
import requests
from pathlib import Path
from typing import Optional

# The original host (mlbb-stats.ridwaanhall.com) no longer resolves. The
# service is now Rone Arena API at arena.rone.dev, which serves the same
# payload shape under a different path, so only the URL changes here.
# Hosts are tried in order and the first that answers wins; MLBB_STATS_URL
# overrides the lot if it moves again.
API_URLS = [
    os.environ.get("MLBB_STATS_URL"),
    "https://arena.rone.dev/api/heroes",
    "https://mlbb-stats.ridwaanhall.com/api/hero-list/?format=json",
]

# Output directories
OUTPUT_DIR = Path(__file__).parent.parent.parent / "frontend" / "public" / "heroes"
HEAD_DIR = OUTPUT_DIR / "head"
THUMB_DIR = OUTPUT_DIR / "thumb"
SMALLMAP_DIR = OUTPUT_DIR / "smallmap"

THUMB_SIZE = 64
THUMB_QUALITY = 80


def detect_thumb_backend() -> Optional[str]:
    """Return the first available thumbnail encoder: pillow, sips, or ffmpeg."""
    try:
        from PIL import Image  # noqa: F401
        return "pillow"
    except ImportError:
        pass
    if shutil.which("sips"):
        return "sips"
    if shutil.which("ffmpeg"):
        return "ffmpeg"
    return None


def generate_thumbnail(
    head_path: Path,
    thumb_path: Path,
    backend: Optional[str] = None,
    size: int = THUMB_SIZE,
    quality: int = THUMB_QUALITY,
) -> bool:
    """Create a square JPEG thumbnail from a hero head PNG."""
    if not head_path.exists():
        return False
    chosen = backend if backend is not None else detect_thumb_backend()
    if chosen is None:
        return False

    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if chosen == "pillow":
            from PIL import Image

            with Image.open(head_path) as img:
                img.convert("RGB").resize((size, size), Image.Resampling.LANCZOS).save(
                    thumb_path, format="JPEG", quality=quality, optimize=True
                )
            return thumb_path.exists()
        if chosen == "sips":
            subprocess.run(
                [
                    "sips", "-z", str(size), str(size),
                    "-s", "format", "jpeg",
                    "-s", "formatOptions", str(quality),
                    str(head_path), "--out", str(thumb_path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return thumb_path.exists()
        if chosen == "ffmpeg":
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error",
                    "-i", str(head_path),
                    "-vf", f"scale={size}:{size}",
                    "-q:v", "4",
                    str(thumb_path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return thumb_path.exists()
    except Exception as exc:
        print(f"  Warning: thumbnail failed for {head_path.name} via {chosen}: {exc}")
    return False

def sanitize_filename(name: str) -> str:
    """Convert hero name to safe filename."""
    # Replace special characters
    safe_name = name.lower()
    safe_name = safe_name.replace(" ", "_")
    safe_name = safe_name.replace("'", "")
    safe_name = safe_name.replace("-", "_")
    safe_name = safe_name.replace(".", "")
    return safe_name

def download_image(url: str, output_path: Path) -> bool:
    """Download image from URL to local path."""
    try:
        response = requests.get(url, timeout=30)
        response.raise_for_status()
        
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(response.content)
        return True
    except Exception as e:
        print(f"  Error downloading {url}: {e}")
        return False

PAGE_SIZE = 200
MAX_PAGES = 10
HEADERS = {"User-Agent": "mlbb-draft-picks/0.2 (hero portrait sync)"}


def fetch_hero_list():
    """
    Every hero, following pagination.

    The Arena API pages with `size` and `index` and defaults to 20 per page.
    Taking the first page and calling it the hero list silently truncated the
    mapping from 130 entries to 20, which the console reads to decide whether
    a portrait exists - so every hero past the first page would have rendered
    a monogram despite having an image on disk. Ask for a large page and keep
    following until a page comes back short.
    """
    for url in API_URLS:
        if not url:
            continue
        try:
            print(f"  trying {url} ...")
            records, index = [], 1
            while index <= MAX_PAGES:
                response = requests.get(
                    url, timeout=40, headers=HEADERS,
                    params={"size": PAGE_SIZE, "index": index},
                )
                response.raise_for_status()
                payload = response.json()
                page = payload.get("data", {}).get("records") or []
                records.extend(page)
                if len(page) < PAGE_SIZE:
                    break
                index += 1
                print(f"    page {index}...")

            if records:
                print(f"    got {len(records)} records")
                return {"data": {"records": records}}
            print("    answered, but carried no records")
        except Exception as exc:
            print(f"    {type(exc).__name__}: {str(exc)[:120]}")
    return None


def main():
    print("Fetching hero list from MLBB Stats API...")

    data = fetch_hero_list()
    if data is None:
        print(
            "\nNo endpoint answered. The image source is third-party and has "
            "moved once already.\nSet MLBB_STATS_URL to a working hero-list URL "
            "and re-run, e.g.\n  MLBB_STATS_URL=https://example.com/api/heroes "
            "python backend/scripts/download_hero_images.py"
        )
        return

    # Existing files are kept: this script is re-run to pick up new heroes,
    # and re-downloading 130 unchanged portraits wastes the source's bandwidth.
    skip_existing = os.environ.get("REDOWNLOAD") != "1"
    
    records = data.get("data", {}).get("records", [])
    print(f"Found {len(records)} heroes"
          f"{' (skipping ones already downloaded)' if skip_existing else ''}")
    
    # Create output directories
    HEAD_DIR.mkdir(parents=True, exist_ok=True)
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    SMALLMAP_DIR.mkdir(parents=True, exist_ok=True)

    thumb_backend = detect_thumb_backend()
    if thumb_backend is None:
        print("Notice: no Pillow, sips, or ffmpeg found; skipping 64x64 JPEG thumbnails.")
    else:
        print(f"Thumbnail backend: {thumb_backend}")

    # Track hero mapping for frontend
    hero_mapping = {}

    success_count = 0
    thumb_count = 0
    error_count = 0

    for i, record in enumerate(records):
        hero_data = record.get("data", {}).get("hero", {}).get("data", {})
        hero_id = record.get("data", {}).get("hero_id")

        name = hero_data.get("name", "")
        head_url = hero_data.get("head", "")
        smallmap_url = hero_data.get("smallmap", "")

        if not name:
            continue

        safe_name = sanitize_filename(name)
        head_path = HEAD_DIR / f"{safe_name}.png"
        thumb_path = THUMB_DIR / f"{safe_name}.jpg"
        smallmap_path = SMALLMAP_DIR / f"{safe_name}.png"

        if skip_existing and head_path.exists() and smallmap_path.exists():
            if not thumb_path.exists() and generate_thumbnail(head_path, thumb_path, backend=thumb_backend):
                thumb_count += 1
            hero_mapping[name] = {
                "id": hero_id,
                "safe_name": safe_name,
                "head": f"/heroes/head/{safe_name}.png",
                "thumb": f"/heroes/thumb/{safe_name}.jpg" if thumb_path.exists() else None,
                "smallmap": f"/heroes/smallmap/{safe_name}.png",
            }
            success_count += 1
            continue

        print(f"[{i+1}/{len(records)}] Downloading {name}...")
        head_success = download_image(head_url, head_path) if head_url else False
        smallmap_success = download_image(smallmap_url, smallmap_path) if smallmap_url else False
        thumb_success = (
            generate_thumbnail(head_path, thumb_path, backend=thumb_backend)
            if head_success else False
        )
        if thumb_success:
            thumb_count += 1

        if head_success and smallmap_success:
            success_count += 1
        else:
            error_count += 1

        # Add to mapping
        hero_mapping[name] = {
            "id": hero_id,
            "safe_name": safe_name,
            "head": f"/heroes/head/{safe_name}.png" if head_success else None,
            "thumb": f"/heroes/thumb/{safe_name}.jpg" if thumb_success else None,
            "smallmap": f"/heroes/smallmap/{safe_name}.png" if smallmap_success else None,
        }
    
    on_disk = len(list(HEAD_DIR.glob("*.png")))
    if len(hero_mapping) < on_disk:
        print(
            f"\nRefusing to write mapping: {len(hero_mapping)} entries against "
            f"{on_disk} images on disk. A short mapping makes the console show "
            f"monograms for heroes whose portraits are present."
        )
        return

    # Save mapping file
    mapping_path = OUTPUT_DIR / "hero_mapping.json"
    with open(mapping_path, "w", encoding="utf-8") as f:
        json.dump(hero_mapping, f, indent=2, ensure_ascii=False)
    
    print(f"\n{'='*50}")
    print(f"Download complete!")
    print(f"  Success: {success_count}")
    print(f"  Thumbnails generated: {thumb_count}")
    print(f"  Errors: {error_count}")
    print(f"  Mapping saved to: {mapping_path}")
    print(f"  Images saved to: {OUTPUT_DIR}")

if __name__ == "__main__":
    main()
