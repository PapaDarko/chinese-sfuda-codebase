#!/usr/bin/env python3
"""Export DICOM slices as PNGs only when their HU-scaled BMP matches a reference."""

import argparse
from collections import defaultdict
import csv
from hashlib import sha256
from io import BytesIO
import logging
from pathlib import Path
from pathlib import PurePosixPath
import re
import sys
import tempfile

import numpy as np
from PIL import Image
from pydicom.errors import InvalidDicomError

if __package__:
    from .dicom_to_png import read_frames, window_hu
else:
    try:
        from dicom_to_png import read_frames, window_hu
    except ModuleNotFoundError as error:
        if error.name != "dicom_to_png":
            raise
        project_root = Path(__file__).resolve().parents[1]
        if str(project_root) not in sys.path:
            sys.path.insert(0, str(project_root))
        from preprocessing.dicom_to_png import read_frames, window_hu


HU_MIN = -1200
HU_MAX = 600
PNG_WINDOW_CENTER = -600
PNG_WINDOW_WIDTH = 1500
CLASS_IDS = {"0", "1", "2"}
CLASS_NAMES = {
    "0": "benign",
    "1": "acc",
    "2": "scc",
}


def parse_arguments():
    project_dir = Path(__file__).resolve().parents[1]
    input_dir = project_dir / "data" / "input"
    parser = argparse.ArgumentParser(
        description=(
            "Convert each patient's DICOM slices to HU-scaled BMPs in memory, "
            "then save windowed PNGs for exact BMP matches and update annotation "
            "class IDs from classes.txt."
        )
    )
    parser.add_argument(
        "dicom_dir",
        nargs="?",
        type=Path,
        default=input_dir / "dcm",
        help="Patient-level DICOM folder (default: data/input/dcm)",
    )
    parser.add_argument(
        "bmp_dir",
        nargs="?",
        type=Path,
        default=input_dir / "bmp",
        help="Reference BMP folder (default: data/input/bmp)",
    )
    parser.add_argument(
        "png_dir",
        nargs="?",
        type=Path,
        default=input_dir / "png",
        help="Output PNG folder (default: data/input/png)",
    )
    parser.add_argument(
        "--annotations-csv",
        type=Path,
        default=input_dir / "annotations.csv",
        help="Annotation CSV to update (default: data/input/annotations.csv)",
    )
    parser.add_argument(
        "--classes-file",
        type=Path,
        default=input_dir / "classes.txt",
        help="Class assignments (default: data/input/classes.txt)",
    )
    return parser.parse_args()


def annotation_image_key(value, source):
    image_path = PurePosixPath(value.strip().replace("\\", "/"))
    if image_path.is_absolute() or ".." in image_path.parts:
        raise ValueError(f"Invalid image path in {source}: {value}")

    if len(image_path.parts) == 1:
        match = re.fullmatch(
            r"(\d{4})_+(\d+)\.(?:bmp|png)",
            image_path.name,
            re.IGNORECASE,
        )
        if match:
            return f"{match.group(1)}/{match.group(2)}"
    elif len(image_path.parts) == 2:
        patient_id, filename = image_path.parts
        filename_path = Path(filename)
        if (
            re.fullmatch(r"\d{4}", patient_id)
            and filename_path.suffix.casefold() in {".bmp", ".png"}
            and filename_path.stem.isdigit()
        ):
            return f"{patient_id}/{filename_path.stem}"

    raise ValueError(
        f"Expected <patient>_<image number>.bmp or "
        f"<patient>/<image number>.png in {source}: {value}"
    )


def load_class_assignments(classes_file):
    try:
        lines = classes_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as error:
        raise ValueError(
            f"Could not read class list {classes_file}: {error}"
        ) from error

    assignments = {}
    class_id = None
    for line_number, line in enumerate(lines, start=1):
        value = line.strip()
        if value in CLASS_IDS:
            class_id = value
            continue
        if value.isdecimal():
            raise ValueError(
                f"Unsupported class marker {value!r} on line {line_number} "
                f"of {classes_file}; expected 0, 1, or 2"
            )
        if Path(value).suffix.casefold() != ".bmp":
            continue
        if class_id is None:
            raise ValueError(
                f"BMP listed before a class ID on line {line_number} "
                f"of {classes_file}"
            )

        key = annotation_image_key(value, f"line {line_number} of {classes_file}")
        previous_class_id = assignments.get(key)
        if previous_class_id is not None and previous_class_id != class_id:
            raise ValueError(
                f"Conflicting class assignments for {value} in {classes_file}"
            )
        assignments[key] = class_id

    if not assignments:
        raise ValueError(f"No BMP image assignments found in {classes_file}")
    return assignments


def pixel_key(image):
    rgb = image.convert("RGB")
    dimensions = rgb.size
    digest = sha256(
        dimensions[0].to_bytes(8, "big")
        + dimensions[1].to_bytes(8, "big")
        + rgb.tobytes()
    ).digest()
    return dimensions, digest


def index_reference_bmps(bmp_dir, class_assignments):
    references = defaultdict(list)
    bmp_paths = sorted(
        path
        for path in bmp_dir.rglob("*")
        if path.is_file() and path.suffix.casefold() == ".bmp"
    )
    if not bmp_paths:
        raise ValueError(f"No BMP images found under {bmp_dir}")

    found_assignments = set()
    for path in bmp_paths:
        try:
            annotation_key = annotation_image_key(path.name, str(path))
        except ValueError:
            continue
        if annotation_key not in class_assignments:
            continue

        try:
            with Image.open(path) as image:
                references[pixel_key(image)].append(path)
                found_assignments.add(annotation_key)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise ValueError(f"Could not read reference BMP {path}: {error}") from error

    missing_count = len(class_assignments) - len(found_assignments)
    if missing_count:
        logging.warning(
            "%d BMP file(s) listed in the class list were not found under %s.",
            missing_count,
            bmp_dir,
        )
    if not references:
        raise ValueError(
            f"No BMP files listed in the class list were found under {bmp_dir}"
        )
    return references


def hu_to_bmp(hu_pixels, photometric):
    clipped = np.clip(hu_pixels, HU_MIN, HU_MAX)
    pixels = np.rint((clipped - HU_MIN) * (255.0 / (HU_MAX - HU_MIN)))
    pixels = pixels.astype(np.uint8)
    if photometric == "MONOCHROME1":
        pixels = 255 - pixels

    buffer = BytesIO()
    Image.fromarray(pixels).save(buffer, format="BMP")
    buffer.seek(0)
    with Image.open(buffer) as bmp_image:
        return bmp_image.convert("RGB")


def matches_reference(image, references):
    candidates = references.get(pixel_key(image), ())
    if not candidates:
        return False

    pixels = image.convert("RGB").tobytes()
    for path in candidates:
        with Image.open(path) as reference:
            if reference.convert("RGB").tobytes() == pixels:
                return True
    return False


def update_annotations(annotations_csv, class_assignments):
    try:
        with annotations_csv.open(newline="", encoding="utf-8") as csv_file:
            reader = csv.DictReader(csv_file)
            if not reader.fieldnames or not {
                "image",
                "class_id",
            }.issubset(reader.fieldnames):
                raise ValueError(
                    "CSV must contain 'image' and 'class_id' columns"
                )
            fieldnames = list(reader.fieldnames)
            if "class_name" not in fieldnames:
                fieldnames.append("class_name")
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error) as error:
        raise ValueError(
            f"Could not read annotations CSV {annotations_csv}: {error}"
        ) from error

    updated = 0
    for line_number, row in enumerate(rows, start=2):
        key = annotation_image_key(
            row.get("image") or "",
            f"line {line_number} of {annotations_csv}",
        )
        class_id = class_assignments.get(key)
        if class_id is not None:
            row["class_id"] = class_id
            row["class_name"] = CLASS_NAMES[class_id]
            updated += 1

    if not updated:
        return 0

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=annotations_csv.parent,
            delete=False,
        ) as csv_file:
            temporary_path = Path(csv_file.name)
            writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        temporary_path.replace(annotations_csv)
    except OSError as error:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise ValueError(
            f"Could not write updated annotations CSV {annotations_csv}: {error}"
        ) from error

    return updated


def png_destination(output_dir, patient_id, source_path, frame_index, frame_count):
    stem = source_path.stem
    if frame_count > 1:
        stem = f"{stem}_{frame_index + 1:04d}"
    return output_dir / patient_id / f"{stem}.png"


def main():
    args = parse_arguments()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    dicom_dir = args.dicom_dir.expanduser().resolve()
    bmp_dir = args.bmp_dir.expanduser().resolve()
    png_dir = args.png_dir.expanduser().resolve()
    annotations_csv = args.annotations_csv.expanduser().resolve()
    classes_file = args.classes_file.expanduser().resolve()
    if not dicom_dir.is_dir():
        logging.error("DICOM folder does not exist or is not a directory: %s", dicom_dir)
        return 2
    if not bmp_dir.is_dir():
        logging.error("BMP reference folder does not exist or is not a directory: %s", bmp_dir)
        return 2
    if png_dir == dicom_dir:
        logging.error("PNG output folder must not be the DICOM input folder.")
        return 2

    try:
        class_assignments = load_class_assignments(classes_file)
        references = index_reference_bmps(bmp_dir, class_assignments)
        updated_annotations = update_annotations(
            annotations_csv, class_assignments
        )
    except ValueError as error:
        logging.error("%s", error)
        return 2
    logging.info(
        "Updated class_id and class_name for %d annotation row(s) from %s.",
        updated_annotations,
        classes_file,
    )

    patient_dirs = sorted(path for path in dicom_dir.iterdir() if path.is_dir())
    dicom_count = 0
    matched_count = 0
    failed_count = 0
    for patient_dir in patient_dirs:
        dicom_paths = sorted(
            path
            for path in patient_dir.iterdir()
            if path.is_file() and path.suffix.casefold() == ".dcm"
        )
        if not dicom_paths:
            continue

        patient_matches = 0
        logging.info(
            "Processing patient %s (%d DICOM files).",
            patient_dir.name,
            len(dicom_paths),
        )
        for source_path in dicom_paths:
            dicom_count += 1
            try:
                frames, photometric = read_frames(source_path)
                for frame_index, frame in enumerate(frames):
                    bmp_image = hu_to_bmp(frame, photometric)
                    if not matches_reference(bmp_image, references):
                        continue

                    png_pixels = window_hu(
                        frame, PNG_WINDOW_CENTER, PNG_WINDOW_WIDTH
                    )
                    destination = png_destination(
                        png_dir,
                        patient_dir.name,
                        source_path,
                        frame_index,
                        len(frames),
                    )
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    Image.fromarray(png_pixels).save(destination, format="PNG")
                    matched_count += 1
                    patient_matches += 1
            except (
                InvalidDicomError,
                OSError,
                ValueError,
                TypeError,
                RuntimeError,
                NotImplementedError,
                EOFError,
                AttributeError,
                Image.DecompressionBombError,
            ) as error:
                logging.error("Could not process %s: %s", source_path, error)
                failed_count += 1

        logging.info(
            "Patient %s: wrote %d matching PNG frame(s).",
            patient_dir.name,
            patient_matches,
        )

    if dicom_count == 0:
        logging.error(
            "No .dcm files found directly in patient folders under %s.", dicom_dir
        )
        return 1

    logging.info(
        "Processed %d DICOM file(s); wrote %d matching PNG frame(s) to %s; "
        "%d file(s) failed.",
        dicom_count,
        matched_count,
        png_dir,
        failed_count,
    )
    return 1 if failed_count else 0


if __name__ == "__main__":
    sys.exit(main())
