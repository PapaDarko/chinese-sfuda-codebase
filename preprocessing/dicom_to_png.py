#!/usr/bin/env python3
"""Convert DICOM CT images to windowed grayscale PNG files."""

import argparse
import csv
import logging
import math
import re
import sys
from pathlib import Path

import numpy as np
import pydicom
from pydicom.errors import InvalidDicomError
from pydicom.pixels import apply_modality_lut
from PIL import Image


OUTPUT_SIZE = (512, 512) # I will use this size for the output PNG images


def window_hu(pixels, center, width):
    """Apply the DICOM LINEAR window function to pixels already in HU."""
    if width == 1:
        return np.where(pixels <= center - 0.5, 0, 255).astype(np.uint8)

    windowed = ((pixels - (center - 0.5)) / (width - 1) + 0.5) * 255
    return np.rint(np.clip(windowed, 0, 255)).astype(np.uint8)


def parse_arguments():
    project_dir = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description=(
            "Convert DICOM CT images to PNG using the supplied HU window center "
            "and width. Only ACC images (class_id=1) in annotations.csv are converted."
        )
    )
    parser.add_argument(
        "input_dir",
        type=Path,
        nargs="?",
        default=project_dir / "data" / "input" / "dcm",
        help="Folder containing DICOM images (default: data/input/dcm)",
    )
    parser.add_argument(
        "output_dir",
        type=Path,
        nargs="?",
        default=project_dir / "data" / "input" / "png",
        help="Folder for PNG images (default: data/input/png)",
    )
    parser.add_argument(
        "--annotations-csv",
        type=Path,
        default=project_dir / "data" / "input" / "annotations.csv",
        help="CSV with ACC images (class_id=1) to convert (default: data/input/annotations.csv)",
    )
    parser.add_argument(
        "--window-center",
        "--window-level",
        dest="window_center",
        type=float,
        required=True,
        help="Window center/level in HU",
    )
    parser.add_argument(
        "--window-width",
        type=float,
        required=True,
        help="Positive window width in HU (minimum 1)",
    )
    parser.add_argument(
        "--delete-input",
        action="store_true",
        help="Delete successfully converted files from the input folder after conversion",
    )
    return parser.parse_args()


def read_frames(source_path):
    dataset = pydicom.dcmread(source_path)
    photometric = getattr(dataset, "PhotometricInterpretation", "")
    if photometric not in {"MONOCHROME1", "MONOCHROME2"}:
        raise ValueError(f"unsupported photometric interpretation: {photometric!r}")

    pixels = np.asarray(dataset.pixel_array)
    pixels = np.asarray(apply_modality_lut(pixels, dataset), dtype=np.float64)
    if not np.isfinite(pixels).all():
        raise ValueError("pixel data contains non-finite values after HU conversion")

    frame_count = int(getattr(dataset, "NumberOfFrames", 1))
    if frame_count == 1 and pixels.ndim == 2:
        frames = [pixels]
    elif frame_count > 1 and pixels.ndim == 3 and pixels.shape[0] == frame_count:
        frames = list(pixels)
    else:
        raise ValueError(
            f"unsupported pixel array shape {pixels.shape} for {frame_count} frame(s)"
        )

    return frames, photometric


def frame_destinations(destination_base, frame_count):
    if frame_count == 1:
        return [destination_base]
    return [
        destination_base.with_name(f"{destination_base.stem}_{index + 1:04d}.png")
        for index in range(frame_count)
    ]


def convert_file(source_path, destination_base, center, width):
    frames, photometric = read_frames(source_path)
    destinations = frame_destinations(destination_base, len(frames))

    for frame_index, frame in enumerate(frames):
        image = window_hu(frame, center, width)
        if photometric == "MONOCHROME1":
            image = 255 - image
        destination = destinations[frame_index]
        destination.parent.mkdir(parents=True, exist_ok=True)
        png = Image.fromarray(image).convert("RGB").resize(
            OUTPUT_SIZE, Image.Resampling.BILINEAR
        )
        png.save(destination, format="PNG")


def dicom_sort_key(path):
    stem = path.stem.lstrip("_")
    return (
        tuple(
            (0, int(part)) if part.isdigit() else (1, part.casefold())
            for part in re.split(r"(\d+)", stem)
            if part
        )
        if stem
        else ((1, stem),)
    )


def dicom_path_by_index(patient_id, image_number, dicom_paths):
    ordered_paths = sorted(dicom_paths, key=dicom_sort_key, reverse=True)
    if not 0 <= image_number < len(ordered_paths):
        raise ValueError(
            f"image number {image_number} is outside the valid range "
            f"0-{len(ordered_paths) - 1} ({len(ordered_paths)} DICOM files "
            f"for patient {patient_id})"
        )
    return ordered_paths[image_number]


def annotated_dicom_paths(annotations_csv, input_dir):
    try:
        with annotations_csv.open(newline="", encoding="utf-8") as csv_file:
            reader = csv.DictReader(csv_file)
            if (
                not reader.fieldnames
                or "image" not in reader.fieldnames
                or "class_id" not in reader.fieldnames
            ):
                raise ValueError(
                    f"CSV file must contain 'image' and 'class_id' columns: "
                    f"{annotations_csv}"
                )
            selections = set()
            for row in reader:
                if (row.get("class_id") or "").strip() != "1":
                    continue
                image = row.get("image", "").strip()
                if image:
                    image_path = Path(image.replace("\\", "/"))
                    if (
                        image_path.is_absolute()
                        or len(image_path.parts) != 2
                        or ".." in image_path.parts
                    ):
                        raise ValueError(
                            f"image value must use <patient>/<image number>.png format: {image}"
                        )
                    patient_id = image_path.parts[0]
                    match = re.fullmatch(r"_?(\d+)", image_path.stem)
                    if match is None:
                        raise ValueError(f"image number must be numeric: {image}")
                    selections.add(
                        (patient_id, int(match.group(1)), image_path)
                    )
    except (OSError, UnicodeError, csv.Error) as error:
        raise ValueError(
            f"Could not read annotations CSV {annotations_csv}: {error}"
        ) from error

    if not selections:
        raise ValueError(
            f"No class_id=1 image filenames found in annotations CSV {annotations_csv}"
        )

    selected_images = set()
    for patient_id, image_number, destination_relative in sorted(selections):
        patient_dir = input_dir / patient_id
        if not patient_dir.is_dir():
            logging.warning(
                "No DICOM folder found for patient %s: %s",
                patient_id,
                patient_dir,
            )
            continue
        dicom_paths = [
            path
            for path in patient_dir.iterdir()
            if path.is_file() and path.suffix.casefold() == ".dcm"
        ]
        try:
            source_path = dicom_path_by_index(
                patient_id, image_number, dicom_paths
            )
            selected_images.add(
                (source_path, destination_relative.with_suffix(".png"))
            )
        except ValueError as error:
            logging.warning("%s", error)
    return sorted(selected_images)


def main():
    args = parse_arguments()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    input_dir = args.input_dir.expanduser().resolve()
    output_dir = args.output_dir.expanduser().resolve()
    if not input_dir.is_dir():
        logging.error("Input folder does not exist or is not a directory: %s", input_dir)
        return 2
    if input_dir == output_dir or input_dir in output_dir.parents:
        logging.error("Output folder must differ from and not be inside the input folder.")
        return 2
    annotations_csv = args.annotations_csv.expanduser().resolve()
    try:
        selected_images = annotated_dicom_paths(annotations_csv, input_dir)
    except ValueError as error:
        logging.error("%s", error)
        return 2
    if not math.isfinite(args.window_center):
        logging.error("Window center must be a finite number.")
        return 2
    if not math.isfinite(args.window_width) or args.window_width < 1:
        logging.error("Window width must be a finite number greater than or equal to 1.")
        return 2

    converted = 0
    skipped = 0
    converted_paths = set()
    for source_path, destination_relative in selected_images:
        destination_base = (output_dir / destination_relative).with_suffix(".png")
        try:
            convert_file(
                source_path,
                destination_base,
                args.window_center,
                args.window_width,
            )
        except (
            InvalidDicomError,
            OSError,
            ValueError,
            TypeError,
            RuntimeError,
            NotImplementedError,
            EOFError,
            AttributeError,
        ) as error:
            logging.warning("Skipping %s: %s", source_path, error)
            skipped += 1
            continue
        converted += 1
        converted_paths.add(source_path)

    if converted == 0:
        logging.error("No selected DICOM images were converted from %s.", input_dir)
        return 1
    deletion_errors = 0
    if args.delete_input:
        for source_path in converted_paths:
            try:
                source_path.unlink()
            except OSError as error:
                logging.error("Could not delete converted input file %s: %s", source_path, error)
                deletion_errors += 1

    logging.info(
        "Converted %d DICOM files; skipped %d files.", converted, skipped
    )
    logging.info("PNG images written to %s", output_dir)

    if args.delete_input:
        logging.info("Deleted %d converted input files.", len(converted_paths) - deletion_errors)
        
    if deletion_errors:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
