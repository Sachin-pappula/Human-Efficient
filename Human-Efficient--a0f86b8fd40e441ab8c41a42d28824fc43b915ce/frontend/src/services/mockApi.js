import {
  adaptiveSelections,
  classDistribution,
  dashboardSummary,
  datasets,
  datasetVersions,
  experiments,
  modelRuns,
  modelPerformance,
  perClassMetrics,
  provenance,
  reviews,
  reviewOutcomes,
  roundProgress,
  samples,
  confusionMatrix,
} from '../utils/mockData.js';

const wait = (value, ms = 120) => new Promise((resolve) => setTimeout(() => resolve(value), ms));

export async function getDashboardSummary() {
  return wait({ ...dashboardSummary, reviewOutcomes, classDistribution, roundProgress, modelPerformance, recentDatasets: datasets.slice(0, 3), recentModels: modelRuns, recentReviews: reviews });
}
export async function getDatasets() { return wait(datasets.map((d) => ({ ...d }))); }
export async function getDatasetById(id) {
  const dataset = datasets.find((d) => d.id === id) || datasets[0];
  return wait({ ...dataset, versions: datasetVersions, classDistribution, processingHistory: ['Validation complete', 'Candidate scoring complete', 'Review round R1 complete'], reviewRound: 'R1' });
}
export async function getSamples(filters = {}) {
  let rows = [...samples];
  if (filters.search) rows = rows.filter((s) => s.id.toLowerCase().includes(filters.search.toLowerCase()) || s.currentLabel.includes(filters.search.toLowerCase()));
  if (filters.status && filters.status !== 'all') rows = rows.filter((s) => s.reviewStatus === filters.status);
  if (filters.priority && filters.priority !== 'all') rows = rows.filter((s) => s.priority === filters.priority);
  if (filters.subgroup && filters.subgroup !== 'all') rows = rows.filter((s) => s.subgroup === filters.subgroup);
  return wait(rows);
}
export async function getSampleById(id) { return wait(samples.find((s) => s.id === id) || samples[0]); }
export async function getReviewQueue() { return wait(samples.slice(0, 25).map((s) => ({ ...s, reviewStatus: s.reviewStatus === 'corrected' || s.reviewStatus === 'kept' ? s.reviewStatus : 'pending' }))); }
export async function getReviews() { return wait(reviews.map((r) => ({ ...r }))); }
export async function getReviewById(id) { return wait(reviews.find((r) => r.id === id) || reviews[0]); }
export async function getProvenance() { return wait(provenance.map((p) => ({ ...p }))); }
export async function getModelRuns() { return wait(modelRuns.map((m) => ({ ...m }))); }
export async function getModelById(id) { return wait(modelRuns.find((m) => m.id === id) || modelRuns[1]); }
export async function getEvaluation() { return wait({ metrics: dashboardSummary, perClass: perClassMetrics, confusionMatrix }); }
export async function getComparisons() { return wait(modelPerformance); }
export async function getAdaptiveSelections() { return wait(adaptiveSelections); }
export async function getExperiments() { return wait(experiments); }

export async function submitReview(payload) {
  const review = {
    id: `RV-${String(reviews.length + 1).padStart(4, '0')}`,
    sampleId: payload.sampleId,
    reviewer: payload.reviewer || 'Demo Reviewer',
    decision: payload.decision,
    oldLabel: payload.oldLabel,
    newLabel: payload.decision === 'CORRECT' ? payload.newLabel : payload.oldLabel,
    round: payload.round || 'R1',
    timestamp: new Date().toLocaleString(),
    comment: payload.comment || '',
  };
  reviews.unshift(review);
  const target = samples.find((s) => s.id === payload.sampleId);
  if (target) {
    if (payload.decision === 'CORRECT') {
      target.reviewStatus = 'corrected';
      target.currentLabel = payload.newLabel;
    } else if (payload.decision === 'KEEP') {
      target.reviewStatus = 'kept';
    }
  }
  if (payload.decision === 'CORRECT') {
    provenance.unshift({
      id: `PV-${String(provenance.length + 1).padStart(4, '0')}`,
      sampleId: payload.sampleId,
      originalLabel: target?.originalLabel || payload.oldLabel,
      oldLabel: payload.oldLabel,
      newLabel: payload.newLabel,
      reviewer: payload.reviewer || 'Demo Reviewer',
      reason: payload.comment || 'Human correction recorded.',
      round: payload.round || 'R1',
      datasetVersion: 'v2',
      modelVersion: 'ResNet-18 V2',
      timestamp: review.timestamp,
    });
  }
  return wait(review);
}

export async function uploadDataset(payload) {
  const created = { id: `ds-${Date.now()}`, name: payload.name, version: 'v1', samples: payload.samples || 0, classes: payload.classes || 0, noiseRate: payload.noiseRate || 0, status: 'processing', model: 'Pending', created: new Date().toISOString().slice(0, 10), description: payload.description || 'Newly uploaded dataset.' };
  datasets.unshift(created);
  return wait({ ...created });
}

export const getReviewRoundSummary = () => Promise.resolve({ reviewRoundId: "demo", reviewRound: "R1", status: "completed", selectedCount: 0, reviewedCount: 0, correctedCount: 0, keptCount: 0, disagreedCount: 0, pendingCount: 0, correctionYield: 0, completionPct: 0 });
