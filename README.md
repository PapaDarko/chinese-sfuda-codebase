# Chinese SFUDA Codebase

This repository contains the preprocessing utilities for a source-free unsupervised domain adaptation (SFUDA) study on Chinese CT datasets. The project focuses on quantifying how domain shift from time, geography, and scanner vendor affects model performance.

The datasets used for this work are from:

- [Linyi Central Hospital](https://doi.org/10.5281/zenodo.11024613)
- [Harbin Medical University](https://www.cancerimagingarchive.net/collection/lung-pet-ct-dx/)

## Repository layout

- `requirements.txt` — Python dependencies required by the preprocessing utilities.
- `preprocessing/dicom_tag_extractor.py` — extracts a curated subset of DICOM metadata and writes patient-level JSON aggregates.
- `preprocessing/dicom_to_png.py` — converts DICOM CT slices/volumes listed in `data/input/annotations.csv` to windowed grayscale PNGs.
- `preprocessing/dicom_to_bmp_matches.py` — converts patient DICOMs to HU-scaled BMPs, writes PNGs only for exact matches, and updates annotation class IDs and names from reference BMP folders.
- `preprocessing/norm_annotations.py` — normalizes annotation CSV rows to 2D image and bounding-box columns.
- `preprocessing/resolution_check.py` — recursively verifies 512 x 512 PNG dimensions under `data/input/png/`.
- `preprocessing/grayscale_check.py` — recursively checks that RGB PNGs under `data/input/png/` have identical channels.
- `data/dicom_tag_reference.json` — reference list of DICOM tags retained during metadata extraction.

Preprocessing inputs and generated files stay under `data/input/`: patient
DICOMs belong in `dcm/<patient>/`, converted PNGs are written to `png/`, and
patient-level metadata aggregates are written to `json/`.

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
`image` value in `data/input/annotations.csv` as a patient ID and zero-based
image index. It sorts that patient's DICOM filenames in descending natural
order and converts only the selected files. For example, `0001/41.png`
selects the DICOM at position `41` (in this dataset, `_99.DCM`) and writes
`0001/41.png`. Use `--annotations-csv` to provide a different CSV. Override
the input and output folders with positional arguments:

```sh
python preprocessing/dicom_to_png.py /path/to/dicom-input /path/to/png-output \
  --window-center 40 --window-width 400
```

The conversion process:

- reads each DICOM file
- applies the modality LUT or rescale slope/intercept when available
- applies the requested HU window
- resizes all output images to 512 x 512 pixels
- writes one PNG per frame for multiframe grayscale DICOMs

By default, the input files are kept. Pass `--delete-input` to remove successfully converted DICOM files after export; skipped or failed files are left untouched.

## Export DICOMs matching reference BMPs

Convert each patient’s DICOM slices to BMP using the HU range `[-1200, 600]`.
Only BMPs whose dimensions and decoded RGB pixels exactly match an image under
`data/input/bmp/` are exported as PNG. The PNG uses window center `-600` and
width `1500`, preserves the source dimensions, and is written under
`data/input/png/<patient>/`. BMPs are encoded and compared one frame at a
time; they are not saved as intermediate files.

The script also updates `class_id` and `class_name` in `data/input/annotations.csv` from the
class markers in `data/input/classes.txt` (`0` = benign, `1` = acc, `2` =
scc). Only BMP files listed under one of those markers are used for matching;
other files under `data/input/bmp/` are ignored. Filenames such as
`0001_41.bmp` match annotation paths such as `0001/41.png`. Rows without a
listed BMP filename are left unchanged. Override the CSV and class-list paths
with `--annotations-csv` and `--classes-file`.

```sh
python preprocessing/dicom_to_bmp_matches.py
```

The script defaults to `data/input/dcm/`, `data/input/bmp/`, and
`data/input/png/`, respectively. These folders are siblings under
`data/input/`. Supply all three folders as positional
arguments to use alternate locations:

```sh
python preprocessing/dicom_to_bmp_matches.py \
  /path/to/dicom-input /path/to/reference-bmps /path/to/png-output
```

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

This check is intended for the RGB PNGs produced by `dicom_to_png.py`.
It does not treat the single-channel PNGs produced by
`dicom_to_bmp_matches.py` as RGB grayscale. To check a different folder, pass
it as an argument:

```sh
python preprocessing/grayscale_check.py /path/to/png-output
```

## Update annotation class IDs and names

`dicom_to_bmp_matches.py` uses the standalone class markers in
`data/input/classes.txt` to update `class_id` and `class_name` in
`data/input/annotations.csv`. The marker `0` maps to `benign`, `1` maps to
adenocarcinoma (`acc`), and `2` maps to squamous cell carcinoma (`scc`).

Each standalone `0`, `1`, or `2` marker applies to the following image filenames
until the next marker; repeated markers start another section of that class.
Image names such as `0001_41.bmp` are matched to CSV paths such as
`0001/41.png`. Only existing CSV rows are updated; class-list images missing
from the CSV are not added. Override the inputs with:

```sh
python preprocessing/dicom_to_bmp_matches.py \
  /path/to/dicom-input /path/to/reference-bmps /path/to/png-output \
  --annotations-csv /path/to/annotations.csv \
  --classes-file /path/to/classes.txt
```

## Normalize annotations to 2D

Normalize an annotation CSV to 2D bounding-box columns and add empty
`class_name` and `class_id` columns:

```sh
python preprocessing/norm_annotations.py
```

By default, this updates `data/input/annotations.csv` in place. To normalize a
different source and write to a separate output file:

```sh
python preprocessing/norm_annotations.py \
  --source-csv /path/to/all_anno_3D.csv \
  --output-csv /path/to/annotations.csv
```
