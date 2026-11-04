#!/usr/bin/env python3
"""Aggregate XML bounding-box annotations into a CSV file."""

import argparse
import csv
import logging
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

if __package__:
    from .dicom_to_png import (
        annotation_dicom_candidates,
        annotation_dicom_path,
        dicom_sort_key,
    )
else:
    from dicom_to_png import (
        annotation_dicom_candidates,
        annotation_dicom_path,
        dicom_sort_key,
    )


CLASS_NAMES = {0: "background", 1: "acc", 2: "scc"}
CSV_FIELDS = (
    "filename",
    "xmin",
    "ymin",
    "xmax",
    "ymax",
    "class_id",
    "class_name",
)


def parse_arguments():
    project_dir = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(
        description=(
            "Aggregate XML annotations from the DICOM input folder into "
            "annotations.csv."
        )
    )
    parser.add_argument(
        "data_dir",
        type=Path,
        nargs="?",
        default=project_dir / "data" / "input",
        help="DICOM input folder containing XML annotations (default: data/input)",
    )
    return parser.parse_args()


def load_class_assignments(classes_file):
    try:
        lines = classes_file.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise ValueError(
            f"Could not read class mapping file {classes_file}: {error}"
        ) from error

    assignments = {}
    class_id = None
    for line_number, line in enumerate(lines, start=1):
        value = line.strip()
        if value in {str(class_id) for class_id in CLASS_NAMES}:
            class_id = int(value)
        elif value.lower().endswith(".bmp"):
            if class_id is None:
                raise ValueError(
                    f"Image listed before a class ID on line {line_number} "
                    f"of {classes_file}"
                )
            filename = Path(value).stem
            previous_class_id = assignments.get(filename)
            if previous_class_id is not None and previous_class_id != class_id:
                raise ValueError(
                    f"Conflicting classes for {filename} in {classes_file}"
                )
            assignments[filename] = class_id

    if not assignments:
        raise ValueError(f"No image class assignments found in {classes_file}")
    return assignments


def read_annotation_rows(xml_path, image_filename, class_id):
    root = ET.parse(xml_path).getroot()
    objects = root.findall("object")
    if not objects:
        raise ValueError("missing <object>")

    rows = []
    for index, obj in enumerate(objects, start=1):
        box = obj.find("bndbox")
        if box is None:
            raise ValueError(f"object {index} is missing <bndbox>")

        coordinates = {}
        for field in CSV_FIELDS[1:5]:
            value = box.findtext(field)
            if value is None:
                raise ValueError(f"object {index} is missing <{field}>")
            try:
                coordinates[field] = int(value.strip())
            except ValueError as error:
                raise ValueError(
                    f"object {index} has a non-integer <{field}> value"
                ) from error

        rows.append(
            {
                "filename": image_filename,
                **coordinates,
                "class_id": class_id,
                "class_name": CLASS_NAMES[class_id],
            }
        )
    return rows


def main():
    args = parse_arguments()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    data_dir = args.data_dir.expanduser().resolve()
    if not data_dir.is_dir():
        logging.error("Data folder does not exist or is not a directory: %s", data_dir)
        return 2

    dicom_dir = data_dir / "dcm" if (data_dir / "dcm").is_dir() else data_dir
    annotations_dir = data_dir / "xml" if (data_dir / "xml").is_dir() else dicom_dir
    xml_paths = sorted(
        path
        for path in annotations_dir.rglob("*")
        if path.is_file() and path.suffix.casefold() == ".xml"
    )
    if not xml_paths:
        logging.error(
            "No XML annotations found in %s.",
            annotations_dir,
        )
        return 1

    classes_file = data_dir / "classes.txt"
    try:
        class_assignments = load_class_assignments(classes_file)
    except ValueError as error:
        logging.error("%s", error)
        return 2

    candidate_paths, _ = annotation_dicom_candidates(dicom_dir)
    dicoms_by_patient = {}
    for path in candidate_paths:
        patient_id = path.relative_to(dicom_dir).parts[0]
        dicoms_by_patient.setdefault(patient_id, []).append(path)

    rows = []
    errors = 0
    for xml_path in xml_paths:
        try:
            try:
                class_id = class_assignments[xml_path.stem]
            except KeyError as error:
                raise ValueError(
                    f"no class assignment found for {xml_path.stem} in {classes_file}"
                ) from error
            if xml_path.parent == annotations_dir:
                match = re.fullmatch(r"(.+)_(\d+)", xml_path.stem)
                if match is None:
                    raise ValueError(
                        "annotation filename must be <patient id>_<number>.xml"
                    )
                patient_id = match.group(1)
            else:
                patient_id = xml_path.parent.name

            dicom_paths = sorted(
                dicoms_by_patient.get(patient_id, []),
                key=dicom_sort_key,
            )
            if not dicom_paths:
                raise ValueError(f"no convertible DICOM files found for {patient_id}")

            selected_dicom = annotation_dicom_path(
                xml_path, patient_id, dicom_paths
            )
            image_filename = (
                selected_dicom.relative_to(dicom_dir).with_suffix(".png").as_posix()
            )
            rows.extend(read_annotation_rows(xml_path, image_filename, class_id))
        except (ET.ParseError, OSError, ValueError) as error:
            logging.error("Could not process annotation %s: %s", xml_path, error)
            errors += 1

    if errors:
        logging.error("Could not process %d XML file(s); no CSV was written.", errors)
        return 1

    csv_path = data_dir / "annotations.csv"
    try:
        with csv_path.open("w", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
    except OSError as error:
        logging.error("Could not write annotation CSV %s: %s", csv_path, error)
        return 1

    logging.info(
        "Wrote %d annotation(s) from %d XML file(s) to %s.",
        len(rows),
        len(xml_paths),
        csv_path,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
