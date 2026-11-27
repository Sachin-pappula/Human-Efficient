# Human-Efficient Noisy Training-Data Cleaning and Relabelling Platform — Backend V31

FastAPI + SQLAlchemy + Alembic + PostgreSQL/PyTorch backend.

## V31 ML workflow

1. Discover image classes from `labels.csv` or class folders.
2. Check class coverage against the latest completed model class registry.
3. Require confirmation/rejection for ambiguous class-name mappings; mappings are never applied silently.
4. Train an incremental ResNet-18 classifier. A pretrained ImageNet backbone provides broad visual starting features; the final residual block and classifier are fine-tuned for the uploaded task.
5. Generate out-of-fold predictions when each class has enough samples. Each sample's noise evidence is produced by a model that did not train on that sample.
6. Use label loss, confidence, uncertainty, prediction margin, and pretrained-backbone visual-neighbour support to form a conservative suspicion score.
7. Safe agreement is left out of the human queue.
8. Only very strong disagreements become automatic-correction candidates. Automatic corrections are re-checked with a fresh out-of-fold pass before being applied.
9. Cases that remain uncertain after re-check are sent to the small human review queue.
10. Human review continues to use the hidden current label and derives KEEP/CORRECT server-side.
11. All final decisions retain provenance and the full corrected dataset version can be exported.

## Important research integrity rules

- The app does not claim to know every object in the world.
- A pretrained ImageNet vocabulary/familiarity match is only a hint, never ground truth.
- Automatic relabeling requires multiple supporting signals and independent/out-of-fold evidence.
- When evidence is insufficient, the system does not guess; it routes the case to human review.
- No V2/V3 research result is claimed unless an actual model run exists in the database.

## Run

Create `backend/.env` locally (never commit credentials) with PostgreSQL 18 on port 5433, for example:

```env
DATABASE_URL=postgresql+psycopg://postgres:<PASSWORD>@localhost:5433/human_efficient_noisy_label_platform
```

Then:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8200
```

The app automatically runs Alembic migrations and runtime schema repair at startup.

## Generic upload bundle support

The upload endpoint accepts one or multiple files and inspects every selected file. It also inspects every regular file inside ZIP archives.

Supported image formats: JPG, JPEG, PNG, WEBP, BMP, TIF, TIFF.
Supported metadata/label manifests: CSV, JSON, XLSX, XLS.
Supported ML array artifacts: NPZ.
Supported archive: ZIP.

Generic dataset layouts supported include:

- class folders such as `cat/`, `dog/`, `bottle/`
- image files plus `labels.csv`, `labels.xlsx`, or `labels.xls`
- multiple direct image files plus a label manifest in the same upload
- archives containing images, manifests, metadata, and common train/validation/test/predict split names

Explicit validation/test/prediction splits are inspected and preserved as `dataset_split`; they are not used to train the supervised noise-cleaning model. Only train/unspecified images are training-eligible.

A single unlabeled image is accepted for inspection/inference but is not treated as a supervised training dataset.
