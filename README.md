# Chinese SFUDA Codebase

This repository contains the preprocessing utilities for a source-free unsupervised domain adaptation (SFUDA) study on Chinese CT datasets. The project focuses on quantifying how domain shift from time, geography, and scanner vendor affects model performance.

The datasets used for this work are from:

- [Linyi Central Hospital](https://doi.org/10.5281/zenodo.11024613)
- [Harbin Medical University](https://www.cancerimagingarchive.net/collection/lung-pet-ct-dx/)

## Repository layout

- `requirements.txt` — Python dependencies required by the preprocessing utilities.
- `preprocessing/dicom_tag_extractor.py` — extracts a curated subset of DICOM metadata and writes patient-level JSON aggregates.
- `preprocessing/dicom_to_png.py` — converts annotation-listed DICOM slices/volumes to windowed grayscale PNGs (`class_id=1` when that column exists).
- `preprocessing/annotation_paths.py` — shared helpers for normalizing annotation image paths.
- `preprocessing/draw_annotation_boxes.py` — draws CSV bounding boxes on converted PNGs, with configurable outline/fill styles.
- `preprocessing/norm_annotations.py` — combines `classes.txt` and `all_anno_3D.csv`, normalizes matching rows to 2D image and bounding-box columns, and labels retained rows as ACC.
- `preprocessing/resolution_check.py` — recursively verifies 512 x 512 PNG dimensions under `data/input/png/`.
- `preprocessing/grayscale_check.py` — recursively checks that RGB PNGs under `data/input/png/` have identical channels.
- `data/dicom_tag_reference.json` — reference list of DICOM tags retained during metadata extraction.

By default, preprocessing inputs and generated files use `data/input/`: patient
DICOMs belong in `dcm/<patient>/`, converted PNGs are written to `png/`, and
patient-level metadata aggregates are written to `json/`. Scripts with
directory arguments can use alternate locations.

### Annotation and classification data

- `data/input/classes.txt` contains all BMP filenames that were classified as ACC.
- `data/input/all_anno_3D.csv` contains all BMP filenames that have detection
  coordinates, including 3D bounding-box and slice information.
- `data/input/annotations.csv` combines those two sources by retaining only
  filenames present in both files. The resulting rows provide the joint
  classification and detection dataset: ACC labels from `classes.txt` and
  detection coordinates from `all_anno_3D.csv`.

## Setup

Install the required Python dependencies:

```sh
python -m pip install -r requirements.txt
```

## Repository validation

Run a quick syntax check across the project before using the scripts:

```sh
python -m compileall preprocessing
```

## Extract DICOM metadata

By default, the tag extractor reads DICOM files recursively from
`data/input/dcm/` and writes one `dicom_properties.json` file per patient under
`data/input/json/`:

```sh
python preprocessing/dicom_tag_extractor.py
```

You can override the input and output folders with positional arguments:

```sh
python preprocessing/dicom_tag_extractor.py /path/to/dicom-input /path/to/properties-output
```

By default, the script does not modify or copy the original DICOM files. Each
output JSON aggregates the metadata for one patient and includes:

- `common_properties` — tags with the same value across all processed files
- `properties` — varying tags with occurrence counts, file counts, and file names for each value

The extractor ignores empty values that are uniform across the patient, excludes DICOM values with VR `DA`, `DT`, or `TM`, and omits pixel data tags. Only the universal tag identifiers listed in `data/dicom_tag_reference.json` are retained. Some metadata may contain identifying information, so review outputs before sharing or storing them.

By default, the input files are kept. Pass `--delete-input` to remove successfully processed DICOM files after the metadata aggregates have been written; skipped files are left untouched:

```sh
python preprocessing/dicom_tag_extractor.py --delete-input
```

To write a single aggregate for all files to a custom path instead of patient-level outputs, use:

```sh
python preprocessing/dicom_tag_extractor.py --aggregate-file /path/to/metadata.json
```

## Convert DICOM images to PNG

Convert a DICOM folder to windowed grayscale PNGs by supplying the HU window center and width:

```sh
python preprocessing/dicom_to_png.py \
  --window-center 40 --window-width 400
```

By default the script reads from `data/input/dcm/<patient>/` and uses each
`image` value with `class_id=1` in `data/input/annotations.csv` to identify the
patient folder and image number. It converts only the selected files. A filename
whose numeric stem matches the annotation image number (for example, `41.dcm`
or `00041.dcm`) is preferred. Otherwise, the image number is used as a
zero-based position in the descending natural filename order. For example, `0001/41.png`
selects the matching DICOM numbered `41`, or position `41` if no exact filename
match exists, and writes
`0001/41.png`, matching the annotation path. Legacy image values such as
`0001_41.bmp` are normalized to `0001/41.png`. When the CSV contains a
`class_id` column, only rows with `class_id=1` are converted; otherwise every
listed image is eligible. Multiframe files use the annotation path for the
first frame and add four-digit suffixes for additional frames. Use
`--annotations-csv` to provide a different CSV. Override the input and output
folders with positional arguments:

```sh
python preprocessing/dicom_to_png.py /path/to/dicom-input /path/to/png-output \
  --window-center 40 --window-width 400
```

For each selected DICOM file, the conversion process:

- reads the selected DICOM file
- applies the modality LUT or rescale slope/intercept when available
- applies the requested HU window
- resizes all output images to 512 x 512 pixels
- writes one PNG per frame for multiframe grayscale DICOMs

By default, the input files are kept. Pass `--delete-input` to remove successfully converted DICOM files after export; skipped or failed files are left untouched.

## Draw annotation bounding boxes

Draw boxes from `annotations.csv` over the matching converted PNGs. By default,
the original images stay unchanged and annotated copies are written under
`data/input/png_boxes/`:

```sh
python preprocessing/draw_annotation_boxes.py
```

The script accepts both `x_min`, `y_min`, `x_max`, `y_max` and normalized
`xmin`, `ymin`, `xmax`, `ymax` columns. Use `--style filled` for translucent
filled boxes; customize the color, outline width, and fill opacity as needed:

```sh
python preprocessing/draw_annotation_boxes.py \
  --style filled --color "#00ff00" --width 3 --fill-opacity 80
```

Pass input and output directories positionally, or use `--annotations-csv` to
select another annotation file.

## Check PNG resolutions

For outputs produced by `dicom_to_png.py`, recursively check that every PNG
under `data/input/png/` is 512 x 512 pixels:

```sh
python preprocessing/resolution_check.py
```

The script reports files with unexpected dimensions or unreadable PNGs and exits
with a nonzero status if any PNG fails validation. To check a different folder,
pass it as an argument:

```sh
python preprocessing/resolution_check.py /path/to/png-output
```

## Check PNG grayscale

Recursively check that PNGs under `data/input/png/` are three-channel RGB
grayscale images:

```sh
python preprocessing/grayscale_check.py
```

This check is intended for the RGB PNGs produced by `dicom_to_png.py`. To check
a different folder, pass it as an argument:

```sh
python preprocessing/grayscale_check.py /path/to/png-output
```

## Normalize listed annotations to 2D

Keep only rows from `data/input/all_anno_3D.csv` whose BMP filename also appears
on a line in `data/input/classes.txt`. This is the intersection of the
classification and detection sources. Convert the source `x_min`, `x_max`,
`y_min`, and `y_max` columns into the normalized `xmin`, `ymin`, `xmax`, and
`ymax` columns, and label every retained row as `class_name=acc` and
`class_id=1`. By default, write the joint dataset to
`data/input/annotations.csv`:

```sh
python preprocessing/norm_annotations.py
```

To use a different source or destination, pass explicit paths:

```sh
python preprocessing/norm_annotations.py \
  --source-csv /path/to/all_anno_3D.csv \
  --output-csv /path/to/annotations.csv
```

Use `--classes-file` to provide a different filename list.
