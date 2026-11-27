import axios from 'axios';
import { API_BASE_URL, REQUEST_TIMEOUT_MS, UPLOAD_TIMEOUT_MS, TRAINING_TIMEOUT_MS, USE_MOCK_DATA } from '../utils/config.js';
import * as mock from './mockApi.js';

const client = axios.create({
  baseURL: API_BASE_URL,
  timeout: REQUEST_TIMEOUT_MS,
  headers: { 'Content-Type': 'application/json' },
});

const uploadClient = axios.create({
  baseURL: API_BASE_URL,
  // Dataset uploads may be large and ZIP inspection can take several minutes.
  // Do not let the normal 30-second API timeout abort a valid inspection.
  timeout: UPLOAD_TIMEOUT_MS,
});

const trainingClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: TRAINING_TIMEOUT_MS,
});

function errorMessage(err, fallback = 'Request failed.') {
  if (err?.response?.data?.detail) return err.response.data.detail;
  if (err?.response?.data?.message) return err.response.data.message;
  if (err?.response?.status >= 500) return `Backend error (${err.response.status}). Open http://localhost:8200/docs or restart the FastAPI server.`;
  if (err?.code === 'ERR_NETWORK') {
    return `Cannot reach the backend API. Keep FastAPI running on port 8200, then click Retry.`;
  }
  if (err?.code === 'ECONNABORTED') return 'The dataset upload/inspection timed out. Large ZIP datasets can take several minutes to scan; keep FastAPI running and try again.';
  return err?.message || fallback;
}

async function getWithRetry(path, params, attempts = 2) {
  let lastError;
  for (let attempt = 1; attempt <= attempts; attempt += 1) {
    try {
      return (await client.get(path, { params })).data;
    } catch (err) {
      lastError = err;
      const retryable = !err?.response && attempt < attempts;
      if (!retryable) break;
      await new Promise((resolve) => setTimeout(resolve, 350));
    }
  }
  lastError.userMessage = errorMessage(lastError);
  throw lastError;
}

export function getApiErrorMessage(err, fallback) {
  return err?.userMessage || errorMessage(err, fallback);
}

export const api = {
  // Health intentionally accepts HTTP 503 so the UI can show the backend's
  // exact schema/storage diagnostics instead of turning a degraded backend into
  // a misleading 'offline' state.
  health: () => client.get('/health', { validateStatus: (status) => status < 600 }).then((r) => r.data),
  getDashboardSummary: () => USE_MOCK_DATA ? mock.getDashboardSummary() : getWithRetry('/dashboard'),
  getDatasets: () => USE_MOCK_DATA ? mock.getDatasets() : getWithRetry('/datasets'),
  getDatasetById: (id) => USE_MOCK_DATA ? mock.getDatasetById(id) : getWithRetry(`/datasets/${id}`),
  getSamples: (filters) => USE_MOCK_DATA ? mock.getSamples(filters) : getWithRetry('/samples', filters),
  getSampleById: (id) => USE_MOCK_DATA ? mock.getSampleById(id) : getWithRetry(`/samples/${id}`),
  getReviewSampleById: (id) => USE_MOCK_DATA ? mock.getSampleById(id) : getWithRetry(`/samples/${id}/review`),
  getReviewQueue: (datasetId) => USE_MOCK_DATA ? mock.getReviewQueue() : getWithRetry('/review-queue', datasetId ? { dataset_id: datasetId } : undefined),
  getReviews: () => USE_MOCK_DATA ? mock.getReviews() : getWithRetry('/reviews'),
  getReviewRoundSummary: (roundId) => USE_MOCK_DATA ? (mock.getReviewRoundSummary ? mock.getReviewRoundSummary(roundId) : Promise.resolve(null)) : getWithRetry(`/review-rounds/${roundId}/summary`),
  getReviewById: (id) => USE_MOCK_DATA ? mock.getReviewById(id) : getWithRetry(`/reviews/${id}`),
  submitReview: (payload) => USE_MOCK_DATA ? mock.submitReview(payload) : client.post('/reviews', payload).then((r) => r.data),
  submitHumanLabel: (payload) => {
    if (USE_MOCK_DATA) return mock.submitReview({ ...payload, decision: 'KEEP' });
    return client.post('/reviews/human-label', payload).then((r) => r.data);
  },
  submitDisagreement: (payload) => {
    if (USE_MOCK_DATA) return mock.submitReview({ ...payload, decision: 'DISAGREE' });
    return client.post('/reviews/disagree', payload).then((r) => r.data);
  },
  finalizeReviewRound: (roundId) => USE_MOCK_DATA ? Promise.reject(new Error('Review-round finalization requires the real backend API.')) : client.post(`/review-rounds/${roundId}/finalize`).then((r) => r.data),
  getProvenance: () => USE_MOCK_DATA ? mock.getProvenance() : getWithRetry('/provenance'),
  getModelRuns: () => USE_MOCK_DATA ? mock.getModelRuns() : getWithRetry('/models'),
  getModelById: (id) => USE_MOCK_DATA ? mock.getModelById(id) : getWithRetry(`/models/${id}`),
  getEvaluation: () => USE_MOCK_DATA ? mock.getEvaluation() : getWithRetry('/evaluations/latest'),
  getEvaluationByModel: (id) => USE_MOCK_DATA ? mock.getEvaluation() : getWithRetry(`/evaluations/${id}`),
  getComparisons: () => USE_MOCK_DATA ? mock.getComparisons() : getWithRetry('/comparisons'),
  getAdaptiveSelections: (datasetId) => USE_MOCK_DATA ? mock.getAdaptiveSelections() : getWithRetry('/adaptive/selections', datasetId ? { dataset_id: datasetId } : undefined),
  getExperiments: () => USE_MOCK_DATA ? mock.getExperiments() : getWithRetry('/experiments'),
  getTrainingProgress: (datasetId) => USE_MOCK_DATA ? Promise.resolve({ status: 'idle', progress: 0, message: 'No training job is running.' }) : getWithRetry(`/models/training-progress/${datasetId}`),
  trainModel: (datasetId, payload) => {
    if (USE_MOCK_DATA) return Promise.reject(new Error('Model training requires the real backend API.'));
    const form = new FormData();
    form.append('epochs', String(payload.epochs ?? 3));
    form.append('batch_size', String(payload.batchSize ?? 16));
    form.append('learning_rate', String(payload.learningRate ?? 0.001));
    if (payload.reviewBudget !== undefined && payload.reviewBudget !== null && payload.reviewBudget !== '') {
      form.append('review_budget', String(payload.reviewBudget));
    }
    return trainingClient.post(`/models/train/${datasetId}`, form).then((r) => r.data);
  },
  predictImage: (modelId, file) => {
    if (USE_MOCK_DATA) return Promise.reject(new Error('Prediction requires the real backend API.'));
    const form = new FormData();
    form.append('file', file);
    return uploadClient.post(`/models/predict/${modelId}`, form).then((r) => r.data);
  },
  importEvidenceArtifacts: (payload) => {
    if (USE_MOCK_DATA) return Promise.reject(new Error('Artifact import requires the real backend API.'));
    return uploadClient.post('/evidence/import-artifacts', payload).then((r) => r.data);
  },
  importEvaluation: (payload) => {
    if (USE_MOCK_DATA) return Promise.reject(new Error('Evaluation import requires the real backend API.'));
    return uploadClient.post('/evaluations/import', payload).then((r) => r.data);
  },
  importAdaptiveArtifacts: (payload) => {
    if (USE_MOCK_DATA) return Promise.reject(new Error('Adaptive artifact import requires the real backend API.'));
    return uploadClient.post('/evidence/import-adaptive', payload).then((r) => r.data);
  },
  importEvidence: (payload) => {
    if (USE_MOCK_DATA) return Promise.reject(new Error('Evidence import requires the real backend API.'));
    return uploadClient.post('/evidence/import', payload).then((r) => r.data);
  },
  getDatasetCompatibility: (datasetId, modelId) => USE_MOCK_DATA ? Promise.reject(new Error('Compatibility analysis requires the real backend API.')) : getWithRetry(`/compatibility/${datasetId}`, modelId ? { model_id: modelId } : undefined),
  saveClassMapping: (payload) => {
    if (USE_MOCK_DATA) return Promise.reject(new Error('Class mapping requires the real backend API.'));
    return client.post('/compatibility/mappings', payload).then((r) => r.data);
  },
  getModelClasses: (modelId) => USE_MOCK_DATA ? Promise.reject(new Error('Model class registry requires the real backend API.')) : getWithRetry(`/models/${modelId}/classes`),
  getAutomaticCorrections: (modelId) => USE_MOCK_DATA ? Promise.resolve([]) : getWithRetry(`/models/${modelId}/automatic-corrections`),
  recheckAutomaticCorrections: (modelId) => {
    if (USE_MOCK_DATA) return Promise.reject(new Error('Automatic correction recheck requires the real backend API.'));
    return client.post(`/models/${modelId}/recheck-auto-corrections`).then((r) => r.data);
  },
  getUploadJob: (jobId) => USE_MOCK_DATA ? Promise.reject(new Error('Upload jobs require the real backend API.')) : getWithRetry(`/uploads/jobs/${jobId}`),
  uploadDataset: (payload) => {
    if (USE_MOCK_DATA) return mock.uploadDataset(payload);
    const form = payload instanceof FormData ? payload : new FormData();
    return uploadClient.post('/uploads/dataset', form).then((r) => r.data);
  },
};

export default api;
