#!/usr/bin/env python3
"""Normalize an annotation CSV to the 2D training format."""

import argparse
import csv
import logging
import sys
import tempfile
import re
from pathlib import Path


FIELD_NAMES = [
    "id",
    "image",
    "xmin",
    "ymin",
    "xmax",
    "ymax",
    "class_name",
    "class_id",
]


def parse_arguments():
    project_dir = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description="Normalize an annotation CSV to 2D rows with null classes."
    )
    parser.add_argument(
        "--source-csv",
        type=Path,
        default=project_dir / "data" / "input" / "annotations.csv",
        help="Source annotation CSV (default: data/input/annotations.csv)",
    )
    parser.add_argument(
        "--output-csv",
        type=Path,
        default=None,
        help="Output CSV (default: overwrite --source-csv)",
    )
    return parser.parse_args()


def normalize_image(value):
    image = value.strip().replace("\\", "/")
    filename = Path(image).name
    match = re.fullmatch(r"(\d{4})_(.+)\.(?:bmp|png)", filename, re.IGNORECASE)
    if match:
        image = f"{match.group(1)}/{match.group(2)}.png"
    return image


def normalize_row(row, line_number, fieldnames):
    def get_value(*names):
        for name in names:
            if name in fieldnames and row.get(name, "") != "":
                return row[name]
        return ""

    required = ("image",)
    missing = [name for name in required if not get_value(name)]
    if missing:
        raise ValueError(
            f"Missing {', '.join(missing)} on line {line_number}"
        )

    index = get_value("index", "id")
    image = normalize_image(get_value("image"))
    if "/" in image:
        patient_id = image.split("/", 1)[0]
    else:
        stem = Path(image).stem
        patient_id = stem.split("_", 1)[0] if "_" in stem else index
    if not index:
        index = str(int(patient_id)) if patient_id.isdigit() else ""

    return {
        "id": str(int(index)) if str(index).isdigit() else index,
        "image": image,
        "xmin": get_value("xmin", "x_min"),
        "ymin": get_value("ymin", "y_min"),
        "xmax": get_value("xmax", "x_max"),
        "ymax": get_value("ymax", "y_max"),
        "class_name": "",
        "class_id": "",
    }


def normalize_annotations(source_csv, output_csv):
    try:
        with source_csv.open(newline="", encoding="utf-8-sig") as csv_file:
            reader = csv.DictReader(csv_file)
            if not reader.fieldnames:
                raise ValueError("Source CSV has no header")
            fieldnames = set(reader.fieldnames)
            if "image" not in fieldnames:
                raise ValueError("Source CSV must contain an 'image' column")
            rows = [
                normalize_row(row, line_number, fieldnames)
                for line_number, row in enumerate(reader, start=2)
            ]
    except (OSError, UnicodeError, csv.Error) as error:
        raise ValueError(f"Could not read source CSV {source_csv}: {error}") from error

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=output_csv.parent,
            delete=False,
        ) as csv_file:
            temporary_path = Path(csv_file.name)
            writer = csv.DictWriter(csv_file, fieldnames=FIELD_NAMES)
            writer.writeheader()
            writer.writerows(rows)
        temporary_path.replace(output_csv)
    except OSError as error:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise ValueError(f"Could not write output CSV {output_csv}: {error}") from error

    return len(rows)


def main():
    args = parse_arguments()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    source_csv = args.source_csv.expanduser().resolve()
    output_csv = (
        args.output_csv.expanduser().resolve()
        if args.output_csv is not None
        else source_csv
    )
    try:
        row_count = normalize_annotations(source_csv, output_csv)
    except ValueError as error:
        logging.error("%s", error)
        return 1

    logging.info(
        "Normalized %d annotation rows in %s.",
        row_count,
        output_csv,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
