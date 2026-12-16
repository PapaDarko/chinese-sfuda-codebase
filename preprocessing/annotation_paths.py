"""Helpers for mapping annotation image values to PNG paths and DICOM indices."""

import re
from pathlib import Path, PurePosixPath


def normalize_image(image):
    normalized = image.strip().replace("\\", "/")
    filename = PurePosixPath(normalized).name
    match = re.fullmatch(r"(\d{4})_(.+)\.(?:bmp|png)", filename, re.IGNORECASE)
    if match:
        normalized = f"{match.group(1)}/{match.group(2)}.png"
    return normalized


def annotation_png_reference(image):
    raw_image = image.strip().replace("\\", "/")
    raw_path = PurePosixPath(raw_image)
    if raw_path.is_absolute() or ".." in raw_path.parts:
        raise ValueError(f"invalid annotation image path: {image}")

    normalized = normalize_image(raw_image)
    image_path = PurePosixPath(normalized)
    if (
        not normalized
        or image_path.is_absolute()
        or ".." in image_path.parts
        or image_path.suffix.casefold() not in {".bmp", ".png"}
    ):
        raise ValueError(f"invalid annotation image path: {image}")

    if len(image_path.parts) == 2:
        patient_id = image_path.parts[0]
        if patient_id in {".", ".."} or ":" in patient_id:
            raise ValueError(f"invalid patient ID in image path: {image}")
        match = re.fullmatch(r"_?(\d+)", image_path.stem)
        if match is None:
            raise ValueError(f"image number must be numeric: {image}")
        number = match.group(1)
        destination = Path(patient_id) / f"{image_path.stem}.png"
    else:
        raise ValueError(
            f"image must use <patient>_<image number>.bmp or "
            f"<patient>/<image number>.png format: {image}"
        )

    return patient_id, int(number), destination


def annotation_output_relative(image):
    """Return the PNG path that conversion and annotation drawing should use."""
    _, _, destination = annotation_png_reference(image)
    return destination
