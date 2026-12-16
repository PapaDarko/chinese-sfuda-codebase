import sys
import unittest
from pathlib import Path

# Let this file run directly without installing the project as a package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from preprocessing.annotation_paths import (
    annotation_output_relative,
    annotation_png_reference,
)
from preprocessing.dicom_to_png import dicom_path_by_index


class AnnotationPathTests(unittest.TestCase):
    def test_current_png_filename_is_preserved(self):
        self.assertEqual(
            annotation_output_relative("0001/41.png"),
            Path("0001/41.png"),
        )

    def test_legacy_filename_is_normalized_to_annotation_png_path(self):
        # Older annotation files can still refer to slices as BMP filenames.
        patient_id, image_number, destination = annotation_png_reference(
            "0001_41.bmp"
        )
        self.assertEqual(patient_id, "0001")
        self.assertEqual(image_number, 41)
        self.assertEqual(destination, Path("0001/41.png"))

    def test_dicom_filename_number_matches_annotation_number(self):
        # A numbered DICOM filename should take precedence over list position.
        dicom_paths = [
            Path("0001/scan_0001.dcm"),
            Path("0001/00041.dcm"),
            Path("0001/42.dcm"),
        ]
        self.assertEqual(
            dicom_path_by_index("0001", 41, dicom_paths),
            Path("0001/00041.dcm"),
        )


if __name__ == "__main__":
    unittest.main()
