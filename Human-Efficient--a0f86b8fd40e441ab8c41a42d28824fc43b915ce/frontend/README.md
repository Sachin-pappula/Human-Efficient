# Human-Efficient Noisy Training-Data Cleaning and Relabelling Platform — Frontend V31

React + Vite frontend for the V31 API.

## Development

```powershell
npm install
npm run dev
```

Open `http://localhost:5173`.

The browser uses `/api` and Vite proxies requests to `http://127.0.0.1:8200`.

## V31 additions

- Dataset Compatibility page for known/new/ambiguous classes.
- Model class registry display.
- New-class expansion workflow and lineage.
- Out-of-fold noise-evidence status in training results.
- Automatic-correction counts and recheck results on Model Details.
- Existing hidden-label human review workflow remains unchanged.

## Generic upload support

Upload Dataset accepts a single file or multiple related files. ZIP archives are inspected member-by-member rather than assuming a particular Kaggle dataset layout.

Accepted formats include ZIP, CSV, JSON, NPZ, XLSX/XLS, JPG/JPEG, PNG, WEBP, BMP, TIF/TIFF. The UI reports the detected structure, files inspected, images, label manifests, class distribution, split hints, warnings, and whether the upload is ready for supervised training.
