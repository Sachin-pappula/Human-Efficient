import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import ProgressBar from '../components/ProgressBar.jsx';
import api from '../services/api.js';

const ACCEPT = '.zip,.csv,.json,.npz,.xlsx,.xls,.jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff,.gif,.jfif';

export default function UploadDataset() {
  const [files, setFiles] = useState([]);
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [classes, setClasses] = useState('');
  const [samples, setSamples] = useState('');
  const [noise, setNoise] = useState('');
  const [status, setStatus] = useState('idle');
  const [error, setError] = useState('');
  const [result, setResult] = useState(null);
  const [progress, setProgress] = useState(0);
  const cancelledRef = useRef(false);

  useEffect(() => () => { cancelledRef.current = true; }, []);

  const totalBytes = useMemo(() => files.reduce((sum, file) => sum + file.size, 0), [files]);

  const submit = async (e) => {
    e.preventDefault();
    if (!files.length) {
      setError('Please select at least one dataset file or image.');
      return;
    }
    setError('');
    setResult(null);
    setProgress(0);
    setStatus('processing');
    cancelledRef.current = false;

    try {
      const form = new FormData();
      files.forEach((item) => form.append('files', item));
      form.append('name', name || (files.length === 1 ? files[0].name : `Upload bundle (${files.length} files)`));
      form.append('description', description);
      if (classes !== '') form.append('classes', String(Number(classes)));
      if (samples !== '') form.append('samples', String(Number(samples)));
      if (noise !== '') form.append('noise_rate', String(Number(noise) / 100));

      const response = await api.uploadDataset(form);
      if (response?.status === 'processing' && response?.jobId) {
        setProgress(Number(response.progress || 0));
        setError('');
        let job = response;
        while (!cancelledRef.current) {
          await new Promise((resolve) => setTimeout(resolve, 2000));
          job = await api.getUploadJob(response.jobId);
          setProgress(Number(job.progress || 0));
          if (job.status === 'completed') {
            setResult(job.result);
            setName(job.result?.name || name || files[0].name);
            setStatus('done');
            return;
          }
          if (job.status === 'failed') {
            throw new Error(job.error || job.message || 'Dataset inspection failed.');
          }
        }
        return;
      }
      setProgress(100);
      setResult(response);
      setName(response.name || name || files[0].name);
      setStatus('done');
    } catch (err) {
      setStatus('error');
      setError(err?.response?.data?.detail || err?.message || 'Dataset upload failed.');
    }
  };

  const clearSelection = () => {
    setFiles([]);
    setResult(null);
    setError('');
    setStatus('idle');
  };

  return (
    <PageContainer
      title="Upload Dataset"
      description="Upload one file, multiple related files, or a ZIP archive. The platform inspects the complete bundle before deciding whether it is ready for supervised training."
    >
      <div className="content-grid two-col">
        <Card title="Dataset registration">
          <form className="form-stack" onSubmit={submit}>
            <label>Dataset name
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Kaggle Scene Dataset" />
            </label>
            <label>Description
              <textarea className="input" rows="4" value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What is this dataset used for?" />
            </label>
            <label>Dataset files
              <input
                className="input"
                type="file"
                multiple
                accept={ACCEPT}
                onChange={(e) => setFiles(Array.from(e.target.files || []))}
              />
            </label>

            {!!files.length && (
              <div className="notice notice-signal">
                <strong>{files.length} file{files.length === 1 ? '' : 's'} selected</strong>
                <div className="mt-2">Combined size: {(totalBytes / (1024 * 1024)).toFixed(2)} MB</div>
                <div className="mt-2 file-list-preview">
                  {files.map((item) => (
                    <div key={`${item.name}-${item.size}`} className="muted">{item.name} · {(item.size / (1024 * 1024)).toFixed(2)} MB</div>
                  ))}
                </div>
                <button className="btn btn-secondary mt-2" type="button" onClick={clearSelection}>Clear selection</button>
              </div>
            )}

            <p className="muted">
              The uploader accepts up to 2 GB per file and 2 GB for the combined upload. Large ZIP archives may take several minutes to upload and inspect. It inspects every selected file and every file inside ZIP archives. It can combine images with CSV/Excel label manifests, infer classes from class folders, detect common train/validation/test/predict split names, and report ambiguous or unlabeled content instead of silently training on it.
            </p>

            <div className="form-grid">
              <label>Samples
                <input className="input" type="number" min="1" value={samples} onChange={(e) => setSamples(e.target.value)} placeholder="Auto-detect" />
              </label>
              <label>Classes
                <input className="input" type="number" min="2" value={classes} onChange={(e) => setClasses(e.target.value)} placeholder="Auto-detect" />
              </label>
              <label>Noise rate (%)
                <input className="input" type="number" min="0" max="100" value={noise} onChange={(e) => setNoise(e.target.value)} placeholder="Optional" />
              </label>
            </div>

            <button className="btn" type="submit" disabled={status === 'processing'}>
              {status === 'processing' ? (progress > 0 ? `Inspecting… ${progress}%` : 'Uploading…') : 'Inspect & validate'}
            </button>

            {status === 'processing' && <ProgressBar value={progress} label={progress < 15 ? 'Uploading dataset' : 'Inspecting upload bundle in the background'} tone="info" />}

            {status === 'processing' && progress === 0 && (
              <p className="muted">Large datasets are processed in the background so the browser and dashboard remain responsive. You can wait on this page while inspection continues.</p>
            )}

            {status === 'done' && result && (
              <div className="notice notice-signal">
                <div><strong>Inspection complete.</strong> Dataset {result.datasetId} is registered.</div>
                <div className="mt-2">
                  Purpose: <strong>{result.inspection?.purpose === 'training_dataset' ? 'Training dataset' : result.inspection?.purpose === 'inspection_or_inference' ? 'Inspection / inference' : 'Metadata bundle'}</strong>
                </div>
                <div className="mt-2">
                  Files inspected: <strong>{result.inspection?.filesInspected ?? result.files?.length ?? files.length}</strong> · images found: <strong>{result.inspection?.imagesFound ?? 0}</strong> · label manifests: <strong>{result.inspection?.labelManifestsFound ?? 0}</strong>
                </div>
                <div className="mt-2">
                  Detected samples: <strong>{Number(result.samples || 0).toLocaleString()}</strong> · classes: <strong>{result.classes ?? 0}</strong> · training ready: <strong>{result.inspection?.readyForTraining ? 'Yes' : 'No'}</strong>
                </div>
                <div className="mt-2">Noise: <strong>{result.noiseRateAvailable ? `${Number(result.noiseRate || 0).toFixed(1)}%` : 'Not available from the uploaded data'}</strong></div>
                <div className="mt-2"><strong>Class distribution:</strong> {Object.entries(result.classDistribution || {}).map(([label, count]) => `${label} (${count})`).join(' · ') || 'Not detected'}</div>
                {!!result.inspection?.splitCounts && Object.keys(result.inspection.splitCounts).length > 0 && (
                  <div className="mt-2"><strong>Detected split hints:</strong> {Object.entries(result.inspection.splitCounts).map(([split, count]) => `${split} (${count})`).join(' · ')}</div>
                )}
                {result.inspection?.warnings?.length > 0 && (
                  <div className="mt-2">
                    <strong>Warnings:</strong>
                    <ul className="compact-list">{result.inspection.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
                  </div>
                )}
                <div className="mt-2 button-row">
                  <Link className="link" to={`/datasets/${result.datasetId}`}>Open dataset</Link>
                  {result.inspection?.readyForTraining && <Link className="link" to={`/datasets/${result.datasetId}/compatibility`}>Check model/class compatibility</Link>}
                </div>
              </div>
            )}

            {error && <div className="notice notice-noise">{error}</div>}
          </form>
        </Card>

        <Card title="What the uploader understands">
          <ul className="checklist">
            <li><StatusBadge tone="info" label="archive"/> ZIP archives are fully inspected; each contained file is classified by role.</li>
            <li><StatusBadge tone="info" label="images"/> JPG, JPEG, PNG, WEBP, BMP, TIF, and TIFF images are supported.</li>
            <li><StatusBadge tone="info" label="labels"/> CSV, XLSX/XLS, and JSON label manifests are inspected and matched to images when possible.</li>
            <li><StatusBadge tone="info" label="structure"/> Class folders and common train/validation/test/predict split hints are detected without dataset-specific rules.</li>
            <li><StatusBadge tone="info" label="safe"/> Unlabeled or ambiguous uploads are registered for inspection/inference, not silently treated as supervised training data.</li>
          </ul>
          <p className="muted">For supervised image training, every training image needs a reliable class label and at least two distinct classes. A single image can be uploaded for inspection/inference, but it cannot by itself train a useful classifier.</p>
          <Link className="link" to="/datasets">View datasets</Link>
        </Card>
      </div>
    </PageContainer>
  );
}
