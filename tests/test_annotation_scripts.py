import csv
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

# Keep direct `python tests/...` runs able to import the project modules.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from preprocessing.dicom_to_png import annotated_dicom_paths
from preprocessing.draw_annotation_boxes import main as draw_annotation_boxes
from preprocessing.norm_annotations import normalize_annotations


class AnnotationScriptTests(unittest.TestCase):
    def test_normalizer_intersects_class_list_and_normalizes_output(self):
        # Only the listed slice should survive, with its ACC label and 2D fields.
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            classes_file = root / "classes.txt"
            source_csv = root / "all_anno_3D.csv"
            output_csv = root / "generated" / "annotations.csv"
            classes_file.write_text("0001_41.bmp\n", encoding="utf-8")
            source_csv.write_text(
                "index,image,x_min,y_min,x_max,y_max,class_name,class_id\n"
                "41,0001_41.bmp,1,2,3,4,other,7\n"
                "42,0001_42.bmp,5,6,7,8,other,7\n",
                encoding="utf-8",
            )

            count = normalize_annotations(source_csv, output_csv, classes_file)

            with output_csv.open(newline="", encoding="utf-8") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(count, 1)
            self.assertEqual(
                rows,
                [
                    {
                        "id": "41",
                        "image": "0001/41.png",
                        "xmin": "1",
                        "ymin": "2",
                        "xmax": "3",
                        "ymax": "4",
                        "class_name": "acc",
                        "class_id": "1",
                    }
                ],
            )

    def test_dicom_selection_uses_only_class_one_rows(self):
        # The converter should ignore non-ACC rows even when their DICOM exists.
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            input_dir = root / "dcm"
            patient_dir = input_dir / "0001"
            patient_dir.mkdir(parents=True)
            selected_dicom = patient_dir / "41.dcm"
            excluded_dicom = patient_dir / "42.dcm"
            selected_dicom.touch()
            excluded_dicom.touch()

            annotations_csv = root / "annotations.csv"
            annotations_csv.write_text(
                "image,class_id\n"
                "0001_41.bmp,1\n"
                "0001_42.bmp,0\n",
                encoding="utf-8",
            )

            selected = annotated_dicom_paths(annotations_csv, input_dir)

            self.assertEqual(
                selected,
                [(selected_dicom, Path("0001/41.png"))],
            )

    def test_box_drawing_writes_annotated_copy_at_normalized_path(self):
        # Draw on a copy so the source PNG stays untouched.
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            input_dir = root / "png"
            source_image = input_dir / "0001" / "41.png"
            source_image.parent.mkdir(parents=True)
            Image.new("RGB", (8, 8), "black").save(source_image)

            annotations_csv = root / "annotations.csv"
            annotations_csv.write_text(
                "image,x_min,y_min,x_max,y_max\n"
                "0001_41.bmp,1,1,5,5\n",
                encoding="utf-8",
            )
            output_dir = root / "png_boxes"

            with patch(
                "sys.argv",
                [
                    "draw_annotation_boxes.py",
                    str(input_dir),
                    str(output_dir),
                    "--annotations-csv",
                    str(annotations_csv),
                ],
            ):
                result = draw_annotation_boxes()

            output_image = output_dir / "0001" / "41.png"
            self.assertEqual(result, 0)
            self.assertTrue(output_image.is_file())
            with Image.open(output_image) as image:
                self.assertEqual(image.getpixel((1, 1)), (255, 0, 0))
            with Image.open(source_image) as image:
                self.assertEqual(image.getpixel((1, 1)), (0, 0, 0))


if __name__ == "__main__":
    unittest.main()
