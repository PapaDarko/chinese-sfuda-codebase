#!/usr/bin/env python3
"""Draw annotation bounding boxes on converted PNG images."""

import argparse
import csv
import logging
import math
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw

if __package__:
    from .annotation_paths import annotation_output_relative
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from annotation_paths import annotation_output_relative


COORDINATE_ALIASES = {
    "xmin": ("xmin", "x_min"),
    "ymin": ("ymin", "y_min"),
    "xmax": ("xmax", "x_max"),
    "ymax": ("ymax", "y_max"),
}


def positive_integer(value):
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a positive integer") from error
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def opacity_value(value):
    try:
        opacity = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be an integer from 0 to 255") from error
    if not 0 <= opacity <= 255:
        raise argparse.ArgumentTypeError("must be an integer from 0 to 255")
    return opacity


def parse_arguments():
    project_dir = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Draw CSV annotation boxes on converted PNG images."
    )
    parser.add_argument(
        "input_dir",
        type=Path,
        nargs="?",
        default=project_dir / "data" / "input" / "png",
        help="Folder containing converted PNGs (default: data/input/png)",
    )
    parser.add_argument(
        "output_dir",
        type=Path,
        nargs="?",
        default=project_dir / "data" / "input" / "png_boxes",
        help="Folder for annotated PNGs (default: data/input/png_boxes)",
    )
    parser.add_argument(
        "--annotations-csv",
        type=Path,
        default=project_dir / "data" / "input" / "annotations.csv",
        help="CSV containing image paths and bounding-box coordinates",
    )
    parser.add_argument(
        "--style",
        choices=("outline", "filled"),
        default="outline",
        help="Bounding-box style (default: outline)",
    )
    parser.add_argument(
        "--color",
        default="red",
        help="Box color as a Pillow color name or hex value (default: red)",
    )
    parser.add_argument(
        "--width",
        type=positive_integer,
        default=2,
        help="Outline width in pixels (default: 2)",
    )
    parser.add_argument(
        "--fill-opacity",
        type=opacity_value,
        default=64,
        help="Fill opacity for --style filled, from 0 to 255 (default: 64)",
    )
    return parser.parse_args()


def coordinate_columns(fieldnames):
    columns = {}
    for coordinate, aliases in COORDINATE_ALIASES.items():
        column = next((name for name in aliases if name in fieldnames), None)
        if column is None:
            raise ValueError(
                "CSV must contain x_min/y_min/x_max/y_max or "
                "xmin/ymin/xmax/ymax coordinate columns"
            )
        columns[coordinate] = column
    return columns


def read_annotations(annotations_csv):
    boxes = defaultdict(list)
    try:
        with annotations_csv.open(newline="", encoding="utf-8-sig") as csv_file:
            reader = csv.DictReader(csv_file)
            if not reader.fieldnames or "image" not in reader.fieldnames:
                raise ValueError(
                    f"CSV file must contain an 'image' column: {annotations_csv}"
                )
            columns = coordinate_columns(reader.fieldnames)
            for line_number, row in enumerate(reader, start=2):
                image = (row.get("image") or "").strip()
                if not image:
                    continue
                try:
                    relative_path = annotation_output_relative(image)
                    coordinates = []
                    for coordinate in ("xmin", "ymin", "xmax", "ymax"):
                        raw_value = (row.get(columns[coordinate]) or "").strip()
                        value = float(raw_value)
                        if not math.isfinite(value):
                            raise ValueError("coordinate must be finite")
                        coordinates.append(round(value))
                    xmin, ymin, xmax, ymax = coordinates
                    if xmax < xmin or ymax < ymin:
                        raise ValueError("maximum coordinate is less than minimum")
                except (ValueError, TypeError) as error:
                    raise ValueError(
                        f"Invalid annotation on line {line_number}: {error}"
                    ) from error
                boxes[relative_path].append((xmin, ymin, xmax, ymax))
    except (OSError, UnicodeError, csv.Error) as error:
        raise ValueError(
            f"Could not read annotations CSV {annotations_csv}: {error}"
        ) from error

    if not boxes:
        raise ValueError(f"No bounding boxes found in annotations CSV {annotations_csv}")
    return boxes


def draw_boxes(input_path, output_path, boxes, color, style, width, fill_opacity):
    with Image.open(input_path) as source:
        image = source.convert("RGBA")

    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    outline = (*color, 255)
    fill = (*color, fill_opacity) if style == "filled" else None
    for box in boxes:
        draw.rectangle(box, outline=outline, fill=fill, width=width)

    Image.alpha_composite(image, overlay).convert("RGB").save(output_path, format="PNG")


def main():
    args = parse_arguments()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    input_dir = args.input_dir.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    annotations_csv = args.annotations_csv.expanduser().resolve()
    if not input_dir.is_dir():
        logging.error("PNG input folder does not exist or is not a directory: %s", input_dir)
        return 2
    if input_dir == output_dir:
        logging.error("Output folder must differ from the PNG input folder.")
        return 2
    try:
        color = ImageColor.getrgb(args.color)[:3]
        boxes_by_image = read_annotations(annotations_csv)
    except (ValueError, OSError) as error:
        logging.error("%s", error)
        return 2

    drawn = 0
    skipped = 0
    for relative_path, boxes in sorted(boxes_by_image.items()):
        input_path = input_dir / relative_path
        output_path = output_dir / relative_path
        try:
            if not input_path.is_file():
                logging.warning("Annotated PNG not found: %s", input_path)
                skipped += 1
                continue
            output_path.parent.mkdir(parents=True, exist_ok=True)
            draw_boxes(
                input_path,
                output_path,
                boxes,
                color,
                args.style,
                args.width,
                args.fill_opacity,
            )
        except OSError as error:
            logging.warning("Could not draw boxes on %s: %s", input_path, error)
            skipped += 1
            continue
        drawn += 1

    if drawn == 0:
        logging.error("No annotated PNGs were written from %s.", input_dir)
        return 1
    logging.info("Drew boxes on %d images; skipped %d images.", drawn, skipped)
    logging.info("Annotated PNG images written to %s", output_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
