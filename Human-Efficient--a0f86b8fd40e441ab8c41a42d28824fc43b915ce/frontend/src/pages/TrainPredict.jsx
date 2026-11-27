import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import PageContainer from '../components/PageContainer.jsx';
import Card from '../components/Card.jsx';
import MetricCard from '../components/MetricCard.jsx';
import LoadingState from '../components/LoadingState.jsx';
import ErrorState from '../components/ErrorState.jsx';
import StatusBadge from '../components/StatusBadge.jsx';
import api from '../services/api.js';

export default function TrainPredict() {
  const [searchParams] = useSearchParams();
  const [datasets, setDatasets] = useState([]);
  const [models, setModels] = useState([]);
  const [datasetId, setDatasetId] = useState('');
  const [epochs, setEpochs] = useState(3);
  const [batchSize, setBatchSize] = useState(16);
  const [learningRate, setLearningRate] = useState(0.001);
  const [reviewBudget, setReviewBudget] = useState('');
  const [training, setTraining] = useState(false);
  const [trainingProgress, setTrainingProgress] = useState(0);
  const [trainingStatus, setTrainingStatus] = useState('idle');
  const [trainingProgressError, setTrainingProgressError] = useState('');
  const [trainResult, setTrainResult] = useState(null);
  const [error, setError] = useState('');
  const [modelId, setModelId] = useState('');
  const [image, setImage] = useState(null);
  const [predicting, setPredicting] = useState(false);
  const [prediction, setPrediction] = useState(null);
  const [compatibility, setCompatibility] = useState(null);
  const [compatibilityError, setCompatibilityError] = useState('');

  useEffect(() => {
    Promise.all([api.getDatasets(), api.getModelRuns()])
      .then(([ds, ms]) => {
        const imageDatasets = Array.isArray(ds) ? ds.filter((x) => x.datasetType === 'image') : [];
        setDatasets(imageDatasets);
        setModels(Array.isArray(ms) ? ms.filter((x) => x.status === 'completed') : []);
        const requested = searchParams.get('dataset');
        if (requested && imageDatasets.some((x) => x.id === requested)) setDatasetId(requested);
      })
      .catch((err) => setError(err?.response?.data?.detail || err?.message || 'Unable to load datasets/models.'));
  }, [trainResult]);

  useEffect(() => {
    if (!training || !datasetId) return undefined;
    let cancelled = false;
    const poll = async () => {
      try {
        const status = await api.getTrainingProgress(datasetId);
        if (cancelled) return;
        setTrainingProgress(Number(status.progress || 0));
        setTrainingStatus(status.status || 'running');
        setTrainingProgressError(status.error || '');
      } catch (err) {
        if (!cancelled) setTrainingProgressError(err?.response?.data?.detail || err?.message || 'Unable to read training progress.');
      }
    };
    poll();
    const timer = window.setInterval(poll, 1000);
    return () => { cancelled = true; window.clearInterval(timer); };
  }, [training, datasetId]);

  useEffect(() => {
    if (!datasetId) { setCompatibility(null); setCompatibilityError(''); return; }
    api.getDatasetCompatibility(datasetId)
      .then(setCompatibility)
      .catch((err) => setCompatibilityError(err?.response?.data?.detail || err?.message || 'Compatibility analysis unavailable.'));
  }, [datasetId]);

  const handleTrain = async (e) => {
    e.preventDefault();
    if (!datasetId) return setError('Select an image dataset first.');
    setTraining(true); setTrainingProgress(0); setTrainingStatus('running'); setTrainingProgressError(''); setError(''); setTrainResult(null); setPrediction(null);
    try {
      const result = await api.trainModel(datasetId, { epochs, batchSize, learningRate, reviewBudget });
      setTrainResult(result);
      setTrainingProgress(100);
      setTrainingStatus('completed');
      setModelId(result.model?.id || '');
    } catch (err) {
      setTrainingStatus('failed');
      setTrainingProgressError(err?.response?.data?.detail || err?.message || 'Model training failed.');
      setError(err?.response?.data?.detail || err?.message || 'Model training failed.');
    } finally { setTraining(false); }
  };

  const handlePredict = async (e) => {
    e.preventDefault();
    if (!modelId) return setError('Train or select a completed model first.');
    if (!image) return setError('Choose an image to classify.');
    setPredicting(true); setError(''); setPrediction(null);
    try {
      setPrediction(await api.predictImage(modelId, image));
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Prediction failed.');
    } finally { setPredicting(false); }
  };

  if (error && !datasets.length && !models.length) return <PageContainer title="Train & Predict"><ErrorState message={error} /></PageContainer>;

  return <PageContainer title="Train & Predict" description="Train a real image classifier on your uploaded labeled images, then use the trained model to guess similar images.">
    <div className="content-grid two-col">
      <Card title="1. Train on your dataset">
        <p className="muted">Upload a ZIP with labeled images first. The training uses transfer learning with pretrained ResNet-18 so the model learns your own classes such as car, bike, airplane, bottle, and others.</p>
        {compatibility ? (
          <div className="notice notice-signal mb-2">
            <strong>{compatibility.classCount} dataset classes detected.</strong> {compatibility.newClasses?.length || 0} new class(es) relative to the latest completed model.
            {compatibility.requiresMappingConfirmation ? ' Review possible class mappings before training.' : ''}
            <div className="mt-2"><Link className="link" to={`/datasets/${datasetId}/compatibility`}>Open Dataset Compatibility</Link></div>
          </div>
        ) : compatibilityError ? <div className="notice notice-caution mb-2">{compatibilityError} <Link className="link" to={`/datasets/${datasetId}/compatibility`}>Open compatibility</Link></div> : null}
        <form className="form-stack" onSubmit={handleTrain}>
          <label>Image dataset
            <select className="input" value={datasetId} onChange={(e) => setDatasetId(e.target.value)}>
              <option value="">Select dataset…</option>
              {datasets.map((d) => <option key={d.id} value={d.id}>{d.name} · {d.samples} images · {d.classes} classes</option>)}
            </select>
          </label>
          <div className="form-grid">
            <label>Epochs<input className="input" type="number" min="1" max="20" value={epochs} onChange={(e) => setEpochs(Number(e.target.value))} /></label>
            <label>Batch size<input className="input" type="number" min="1" max="128" value={batchSize} onChange={(e) => setBatchSize(Number(e.target.value))} /></label>
          </div>
          <label>Learning rate<input className="input" type="number" step="0.00001" min="0.00001" max="0.1" value={learningRate} onChange={(e) => setLearningRate(Number(e.target.value))} /></label>
          <label>Human review budget (optional)
            <input className="input" type="number" min="1" max="1000000" value={reviewBudget} onChange={(e) => setReviewBudget(e.target.value)} placeholder="Automatic: about 10% of high-risk candidates" />
          </label>
          <p className="muted">This controls how many of the samples that actually reach the <strong>human-review candidate pool</strong> are selected for this round. It does not force safe/monitor samples into review. Leave blank for the automatic budget (about 10%, capped at 500).</p>
          <button className="btn btn-primary" disabled={training}>{training ? 'Training model…' : 'Train ResNet-18'}</button>
          {training && <div className="training-progress-panel">
            <div className="training-progress-head"><strong>Training ResNet-18</strong><strong>{trainingProgress}%</strong></div>
            <div className="training-progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow={trainingProgress}><div className="training-progress-fill" style={{ width: `${trainingProgress}%` }} /></div>
            <div className="training-progress-meta"><span>{trainingStatus === 'running' ? 'Training in progress…' : trainingStatus}</span><span>Progress is reported by the backend</span></div>
            {trainingProgressError && <div className="notice notice-caution mt-2">{trainingProgressError}</div>}
          </div>}
        </form>
        {trainResult && <div className="train-results mt-2">
          <div className="train-results-header">
            <div>
              <span className="eyebrow">Training result</span>
              <h3>Model performance</h3>
            </div>
            <span className="status-pill status-pill-success">Completed</span>
          </div>
          <div className="train-result-grid">
            <MetricCard label="Accuracy" value={((trainResult.model?.accuracy ?? 0) * 100).toFixed(1)} unit="%" />
            <MetricCard label="Macro-F1" value={((trainResult.model?.macroF1 ?? 0) * 100).toFixed(1)} unit="%" />
            <MetricCard label="Classes" value={trainResult.training?.classes?.length ?? 0} />
            <MetricCard label="Train images" value={trainResult.training?.trainSamples ?? 0} />
            <MetricCard label="Training time" value={Number(trainResult.training?.trainingTime ?? 0).toFixed(1)} unit="s" />
            <MetricCard label="Review budget" value={trainResult.training?.reviewBudget ?? 0} unit="samples" />
          </div>
          <div className="notice notice-signal train-result-note">{trainResult.training?.note}</div>
          <div className="metric-grid compact mt-2">
            <MetricCard label="New classes" value={Number(trainResult.training?.newClasses?.length || 0)} />
            <MetricCard label="Auto-corrected" value={Number(trainResult.training?.automaticCorrections || 0)} />
            <MetricCard label="Human review" value={Number(trainResult.training?.humanReviewRequired || 0)} />
            <MetricCard label="OOF folds" value={Number(trainResult.training?.oof?.folds || 0)} />
          </div>
          {trainResult.training?.oof?.status !== 'completed' ? <div className="notice notice-caution mt-2">{trainResult.training?.oof?.reason || 'Out-of-fold evidence was not available for this dataset size.'} Automatic relabeling is disabled when the evidence is not sufficiently independent.</div> : null}
          {trainResult.training?.reviewRound && <div className="notice notice-caution train-review-callout">
            <strong>Human review queue</strong>
            <span>{trainResult.training.reviewBudget} high-risk sample(s) selected from {trainResult.training.candidatePool} candidate(s), round {trainResult.training.reviewRound}.</span>
          </div>}
        </div>}
      </Card>

      <Card title="2. Predict a new image">
        <p className="muted">Choose a completed trained model and upload a new image. The model returns the most likely class plus the top alternatives.</p>
        <form className="form-stack" onSubmit={handlePredict}>
          <label>Trained model
            <select className="input" value={modelId} onChange={(e) => setModelId(e.target.value)}>
              <option value="">Select model…</option>
              {models.map((m) => <option key={m.id} value={m.id}>{m.version} · {m.datasetVersion}</option>)}
            </select>
          </label>
          <label>New image
            <input className="input" type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setImage(e.target.files?.[0] || null)} />
          </label>
          <button className="btn btn-signal" disabled={predicting}>{predicting ? 'Predicting…' : 'Predict image'}</button>
        </form>
        {prediction && <div className="prediction-result mt-2">
          <div className="prediction-main"><span>Predicted class</span><strong>{prediction.predicted_label}</strong><StatusBadge tone="signal" label={`${(prediction.confidence * 100).toFixed(1)}% confidence`} /></div>
          <div className="top-predictions">
            {(prediction.top_predictions || []).map((item) => <div key={item.label}><span>{item.label}</span><strong>{(item.confidence * 100).toFixed(1)}%</strong></div>)}
          </div>
        </div>}
      </Card>
    </div>

    <Card title="How this works">
      <div className="workflow-strip">
        <div className="workflow-step"><span>01</span><strong>Upload labeled images</strong><b>→</b></div>
        <div className="workflow-step"><span>02</span><strong>Train transfer-learning model</strong><b>→</b></div>
        <div className="workflow-step"><span>03</span><strong>Score similar images</strong><b>→</b></div>
        <div className="workflow-step"><span>04</span><strong>Review uncertain/mismatched labels</strong></div>
      </div>
      <p className="muted mt-2">The model can only predict classes it was trained on. Better coverage comes from more varied training examples per class; a handful of images may overfit and should not be treated as a production-quality classifier.</p>
    </Card>
  </PageContainer>;
}
