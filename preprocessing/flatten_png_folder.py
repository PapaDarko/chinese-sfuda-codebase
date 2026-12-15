import argparse
import json
import shutil
from pathlib import Path

MANIFEST_NAME = ".png_flatten_manifest.json"


def flatten(source: Path, destination: Path) -> None:
    source = source.resolve()
    destination = destination.resolve()

    if not source.is_dir():
        raise ValueError(f"Source folder does not exist: {source}")
    if destination == source or source in destination.parents:
        raise ValueError("Destination must not be the source folder or inside it.")

    pngs = sorted(
        path for path in source.rglob("*")
        if path.is_file() and path.suffix.lower() == ".png"
    )
    destination.mkdir(parents=True, exist_ok=True)

    manifest_path = destination / MANIFEST_NAME
    if manifest_path.exists():
        raise FileExistsError(f"Manifest already exists: {manifest_path}")

    entries = [
        {
            "flat_name": f"{index:06d}.png",
            "relative_path": original.relative_to(source).as_posix(),
        }
        for index, original in enumerate(pngs, start=1)
    ]

    collisions = [destination / entry["flat_name"] for entry in entries
                  if (destination / entry["flat_name"]).exists()]
    if collisions:
        raise FileExistsError(f"Destination file already exists: {collisions[0]}")

    for original, entry in zip(pngs, entries):
        shutil.copy2(original, destination / entry["flat_name"])

    manifest_path.write_text(
        json.dumps({"version": 1, "files": entries}, indent=2),
        encoding="utf-8",
    )
    print(f"Flattened {len(entries)} PNG files into {destination}")


def unflatten(source: Path, destination: Path) -> None:
    source = source.resolve()
    destination = destination.resolve()
    manifest_path = source / MANIFEST_NAME

    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")
    if destination == source or source in destination.parents:
        raise ValueError("Destination must not be inside the flattened folder.")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("version") != 1 or not isinstance(manifest.get("files"), list):
        raise ValueError("Unsupported or invalid manifest.")

    # Validate all inputs before copying anything.
    copies = []
    for entry in manifest["files"]:
        flat_name = entry["flat_name"]
        relative_path = Path(entry["relative_path"])

        if Path(flat_name).name != flat_name or relative_path.is_absolute():
            raise ValueError(f"Invalid manifest path: {entry}")

        target = (destination / relative_path).resolve()
        if target != destination and destination not in target.parents:
            raise ValueError(f"Manifest path escapes destination: {relative_path}")

        original = source / flat_name
        if not original.is_file():
            raise FileNotFoundError(f"Flattened PNG not found: {original}")
        if target.exists():
            raise FileExistsError(f"Destination file already exists: {target}")

        copies.append((original, target))

    for original, target in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, target)

    print(f"Restored {len(copies)} PNG files into {destination}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Flatten PNGs from patient subfolders and restore them later."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    flatten_parser = subparsers.add_parser("flatten")
    flatten_parser.add_argument("source", type=Path)
    flatten_parser.add_argument("destination", type=Path)

    unflatten_parser = subparsers.add_parser("unflatten")
    unflatten_parser.add_argument("source", type=Path)
    unflatten_parser.add_argument("destination", type=Path)

    args = parser.parse_args()
    try:
        if args.command == "flatten":
            flatten(args.source, args.destination)
        else:
            unflatten(args.source, args.destination)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()