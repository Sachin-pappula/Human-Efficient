export const dashboardSummary = {
  totalDatasets: 3,
  totalSamples: 50000,
  noiseRate: 20,
  suspiciousSamples: 7820,
  pendingReviews: 771,
  samplesReviewed: 5000,
  samplesCorrected: 4229,
  correctionYield: 84.58,
  activeDataset: 'CIFAR-10 Noisy Train',
  activeDatasetVersion: 'v2',
  currentModel: 'ResNet-18 V2',
  accuracy: 0.7935,
  macroF1: 0.7944,
  classGap: 0.249,
};

export const reviewOutcomes = [
  { name: 'CORRECT', value: 4229 },
  { name: 'KEEP', value: 771 },
  { name: 'DISAGREE', value: 0 },
];

export const classDistribution = [
  { className: 'airplane', count: 5000, reviewed: 520 },
  { className: 'automobile', count: 5000, reviewed: 490 },
  { className: 'bird', count: 5000, reviewed: 515 },
  { className: 'cat', count: 5000, reviewed: 560 },
  { className: 'deer', count: 5000, reviewed: 478 },
  { className: 'dog', count: 5000, reviewed: 550 },
  { className: 'frog', count: 5000, reviewed: 480 },
  { className: 'horse', count: 5000, reviewed: 505 },
  { className: 'ship', count: 5000, reviewed: 440 },
  { className: 'truck', count: 5000, reviewed: 462 },
];

export const roundProgress = [
  { round: 'R1', selected: 5000, reviewed: 5000, corrected: 4229, accuracy: 0.7607, classGap: 0.275 },
  { round: 'R2', selected: 5000, reviewed: 0, corrected: 0, accuracy: 0.7860, classGap: 0.258 },
  { round: 'R3', selected: 5000, reviewed: 0, corrected: 0, accuracy: 0.7605, classGap: 0.312 },
];

export const modelPerformance = [
  { version: 'V1', accuracy: 0.7294, macroF1: 0.7318, classGap: 0.354 },
  { version: 'V2', accuracy: 0.7935, macroF1: 0.7944, classGap: 0.249 },
];

const labels = ['airplane','automobile','bird','cat','deer','dog','frog','horse','ship','truck'];

export const datasets = [
  { id: 'ds-001', name: 'CIFAR-10 Noisy Train', version: 'v2', samples: 50000, classes: 10, noiseRate: 20, status: 'active', model: 'ResNet-18 V2', created: '2026-09-20', description: 'Controlled 20% label-noise benchmark with human-reviewed versioning.' },
  { id: 'ds-002', name: 'CIFAR-10 Clean Test', version: 'v1', samples: 10000, classes: 10, noiseRate: 0, status: 'ready', model: 'Reference', created: '2026-09-19', description: 'Held-out evaluation set used for model comparison.' },
  { id: 'ds-003', name: 'CIFAR-10 Candidate Export', version: 'v1', samples: 5000, classes: 10, noiseRate: 84.58, status: 'reviewed', model: 'ResNet-18 V1', created: '2026-09-18', description: 'Phase 9 selected review batch used to demonstrate the human review engine.' },
];

function sample(id, rank) {
  const current = labels[(rank + 3) % labels.length];
  const predicted = labels[(rank + 1) % labels.length];
  const noisy = rank % 5 !== 0;
  return {
    id,
    rank,
    currentLabel: current,
    originalLabel: current,
    predictedLabel: noisy ? predicted : current,
    confidence: Number((0.92 - (rank % 17) * 0.031).toFixed(3)),
    loss: Number((0.42 + (rank % 23) * 0.21).toFixed(3)),
    uncertainty: Number((0.08 + (rank % 19) * 0.035).toFixed(3)),
    suspicionScore: Number((0.94 - (rank % 29) * 0.018).toFixed(3)),
    influenceScore: Number((0.87 - (rank % 31) * 0.019).toFixed(3)),
    diversityScore: Number((0.76 - (rank % 27) * 0.016).toFixed(3)),
    subgroup: labels[rank % labels.length],
    priority: rank <= 10 ? 'HIGH' : rank <= 25 ? 'MEDIUM' : 'LOW',
    reviewStatus: rank <= 5 ? 'pending' : rank % 7 === 0 ? 'corrected' : rank % 11 === 0 ? 'kept' : 'pending',
    selectedReason: rank % 3 === 0 ? 'High candidate score after loss/confidence screening.' : rank % 3 === 1 ? 'Candidate supported by influence and subgroup coverage.' : 'Diversity-aware selection to reduce review redundancy.',
    datasetVersion: rank % 2 ? 'v1' : 'v2',
    modelVersion: rank % 2 ? 'ResNet-18 V1' : 'ResNet-18 V2',
  };
}

export const samples = Array.from({ length: 60 }, (_, i) => sample(`S-${String(i + 1).padStart(5, '0')}`, i + 1));

export const reviews = [
  { id: 'RV-0001', sampleId: 'S-00001', reviewer: 'Reviewer A', decision: 'CORRECT', oldLabel: 'cat', newLabel: 'dog', round: 'R1', timestamp: '2026-09-20 08:15', comment: 'Model evidence strongly contradicts current label.' },
  { id: 'RV-0002', sampleId: 'S-00002', reviewer: 'Reviewer A', decision: 'KEEP', oldLabel: 'ship', newLabel: 'ship', round: 'R1', timestamp: '2026-09-20 08:19', comment: 'Visual content supports the current label.' },
  { id: 'RV-0003', sampleId: 'S-00003', reviewer: 'Reviewer B', decision: 'CORRECT', oldLabel: 'bird', newLabel: 'airplane', round: 'R1', timestamp: '2026-09-20 08:25', comment: 'Selected from high-loss candidate pool.' },
  { id: 'RV-0004', sampleId: 'S-00007', reviewer: 'Reviewer B', decision: 'DISAGREE', oldLabel: 'frog', newLabel: 'frog', round: 'R1', timestamp: '2026-09-20 08:31', comment: 'Evidence is ambiguous; escalate for secondary review.' },
  { id: 'RV-0005', sampleId: 'S-00011', reviewer: 'Reviewer A', decision: 'CORRECT', oldLabel: 'horse', newLabel: 'deer', round: 'R1', timestamp: '2026-09-20 08:39', comment: 'Current label not supported by sample appearance.' },
];

export const provenance = [
  { id: 'PV-0001', sampleId: 'S-00001', originalLabel: 'cat', oldLabel: 'cat', newLabel: 'dog', reviewer: 'Reviewer A', reason: 'Corrected after model evidence + visual review.', round: 'R1', datasetVersion: 'v2', modelVersion: 'ResNet-18 V2', timestamp: '2026-09-20 08:15' },
  { id: 'PV-0002', sampleId: 'S-00003', originalLabel: 'bird', oldLabel: 'bird', newLabel: 'airplane', reviewer: 'Reviewer B', reason: 'High-loss candidate with strong reviewer agreement.', round: 'R1', datasetVersion: 'v2', modelVersion: 'ResNet-18 V2', timestamp: '2026-09-20 08:25' },
];

export const modelRuns = [
  { id: 'model-v1', version: 'V1', name: 'ResNet-18 V1', datasetVersion: 'v1', parent: null, status: 'completed', epochs: 10, batchSize: 128, learningRate: 0.001, trainingTime: 223, started: '2026-09-19 20:00', completed: '2026-09-19 23:43', accuracy: 0.7294, macroF1: 0.7318, classGap: 0.354, architecture: 'ResNet-18', notes: 'Baseline trained on original noisy labels.' },
  { id: 'model-v2', version: 'V2', name: 'ResNet-18 V2', datasetVersion: 'v2', parent: 'V1', status: 'completed', epochs: 10, batchSize: 128, learningRate: 0.001, trainingTime: 241, started: '2026-09-20 06:00', completed: '2026-09-20 10:01', accuracy: 0.7935, macroF1: 0.7944, classGap: 0.249, architecture: 'ResNet-18', notes: 'Demo metrics from the research comparison; CPU retraining may be deferred in this prototype.' },
];

export const perClassMetrics = labels.map((name, index) => ({
  classId: index,
  className: name,
  accuracy: Number((0.66 + (index % 7) * 0.038).toFixed(3)),
  precision: Number((0.67 + (index % 6) * 0.035).toFixed(3)),
  recall: Number((0.64 + (index % 8) * 0.04).toFixed(3)),
  f1: Number((0.65 + (index % 7) * 0.037).toFixed(3)),
}));

export const experiments = [
  { id: 'EXP-001', method: 'Random', k: 5000, precision: 0.2026, recall: 0.2026, noisyFound: 1013, accuracy: 0.7294, macroF1: 0.7318, classGap: 0.354, reviewEffort: 5000, computeTime: 221 },
  { id: 'EXP-002', method: 'Uncertainty', k: 5000, precision: 0.2828, recall: 0.2828, noisyFound: 1414, accuracy: 0.7412, macroF1: 0.7440, classGap: 0.321, reviewEffort: 5000, computeTime: 219 },
  { id: 'EXP-003', method: 'Loss', k: 5000, precision: 0.9542, recall: 0.9542, noisyFound: 4771, accuracy: 0.7935, macroF1: 0.7944, classGap: 0.249, reviewEffort: 5000, computeTime: 223 },
  { id: 'EXP-004', method: 'Confidence', k: 5000, precision: 0.9542, recall: 0.9542, noisyFound: 4771, accuracy: 0.7935, macroF1: 0.7944, classGap: 0.249, reviewEffort: 5000, computeTime: 223 },
  { id: 'EXP-005', method: 'Suspicion', k: 5000, precision: 0.7904, recall: 0.7904, noisyFound: 3952, accuracy: 0.7811, macroF1: 0.7840, classGap: 0.272, reviewEffort: 5000, computeTime: 231 },
  { id: 'EXP-006', method: 'Influence', k: 5000, precision: 0.7616, recall: 0.3807, noisyFound: 3808, accuracy: 0.7745, macroF1: 0.7771, classGap: 0.301, reviewEffort: 5000, computeTime: 255 },
  { id: 'EXP-007', method: 'Diversity', k: 5000, precision: 0.2086, recall: 0.1043, noisyFound: 1043, accuracy: 0.7201, macroF1: 0.7228, classGap: 0.366, reviewEffort: 5000, computeTime: 17 },
  { id: 'EXP-008', method: 'Adaptive', k: 5000, precision: 0.8458, recall: 0.4229, noisyFound: 4229, accuracy: 0.7607, macroF1: 0.7628, classGap: 0.275, reviewEffort: 5000, computeTime: 248 },
];

export const confusionMatrix = [
  [92,2,1,0,0,0,1,0,2,2],
  [1,91,0,0,0,0,0,0,1,7],
  [3,0,78,7,4,4,2,1,0,1],
  [1,0,6,74,4,9,2,2,0,2],
  [1,0,3,3,83,2,1,4,0,3],
  [0,0,4,7,2,79,1,4,1,2],
  [1,0,5,5,3,2,82,1,0,1],
  [0,0,1,2,4,4,0,86,0,3],
  [3,1,0,0,0,0,0,0,93,3],
  [2,6,0,0,1,0,0,1,2,88],
];

export const adaptiveSelections = samples.slice(0, 18).map((s, index) => ({
  sampleId: s.id,
  round: 'R1',
  rank: index + 1,
  score: Number((0.93 - index * 0.018).toFixed(3)),
  reason: index % 2 === 0 ? 'Loss-screened candidate, diversified by embedding distance.' : 'High candidate score with subgroup coverage need.',
  lossComponent: Number((0.95 - index * 0.02).toFixed(3)),
  influenceComponent: Number((0.84 - index * 0.018).toFixed(3)),
  diversityComponent: Number((0.71 + (index % 4) * 0.03).toFixed(3)),
  subgroupComponent: Number((0.62 + (index % 5) * 0.05).toFixed(3)),
  feedbackComponent: Number((0.3 + (index % 3) * 0.06).toFixed(3)),
}));

export const datasetVersions = [
  { id: 'dv-1', version: 'v1', parent: null, created: '2026-09-18', samples: 50000, noiseRate: 20, note: 'Original noisy labels.' },
  { id: 'dv-2', version: 'v2', parent: 'v1', created: '2026-09-20', samples: 50000, noiseRate: 11.54, note: 'Phase 9 corrected review batch applied.' },
];

export { labels };
