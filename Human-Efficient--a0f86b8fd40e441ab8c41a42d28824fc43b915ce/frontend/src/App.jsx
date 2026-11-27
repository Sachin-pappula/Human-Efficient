import { Navigate, Route, Routes } from 'react-router-dom';
import MainLayout from './layouts/MainLayout.jsx';

import Dashboard from './pages/Dashboard.jsx';
import Datasets from './pages/Datasets.jsx';
import UploadDataset from './pages/UploadDataset.jsx';
import DatasetDetails from './pages/DatasetDetails.jsx';
import DatasetCompatibility from './pages/DatasetCompatibility.jsx';
import SuspiciousSamples from './pages/SuspiciousSamples.jsx';
import SampleDetails from './pages/SampleDetails.jsx';
import ReviewQueue from './pages/ReviewQueue.jsx';
import HumanReview from './pages/HumanReview.jsx';
import ReviewHistory from './pages/ReviewHistory.jsx';
import ReviewDetails from './pages/ReviewDetails.jsx';
import LabelProvenance from './pages/LabelProvenance.jsx';
import ModelRuns from './pages/ModelRuns.jsx';
import TrainPredict from './pages/TrainPredict.jsx';
import ModelDetails from './pages/ModelDetails.jsx';
import Evaluation from './pages/Evaluation.jsx';
import ModelComparison from './pages/ModelComparison.jsx';
import AdaptivePrioritization from './pages/AdaptivePrioritization.jsx';
import Experiments from './pages/Experiments.jsx';
import NotFound from './pages/NotFound.jsx';

function App() {
  return (
    <Routes>
      <Route element={<MainLayout />}>
        <Route index element={<Navigate to="/dashboard" replace />} />
        <Route path="dashboard" element={<Dashboard />} />

        <Route path="datasets" element={<Datasets />} />
        <Route path="datasets/upload" element={<UploadDataset />} />
        <Route path="datasets/:id" element={<DatasetDetails />} />
        <Route path="datasets/:id/compatibility" element={<DatasetCompatibility />} />

        <Route path="samples" element={<SuspiciousSamples />} />
        <Route path="samples/:id" element={<SampleDetails />} />

        <Route path="review-queue" element={<ReviewQueue />} />
        <Route path="review-queue/:id" element={<HumanReview />} />

        <Route path="reviews" element={<ReviewHistory />} />
        <Route path="reviews/:id" element={<ReviewDetails />} />

        <Route path="provenance" element={<LabelProvenance />} />

        <Route path="models" element={<ModelRuns />} />
        <Route path="train-predict" element={<TrainPredict />} />
        <Route path="models/:id" element={<ModelDetails />} />

        <Route path="evaluation" element={<Evaluation />} />
        <Route path="comparison" element={<ModelComparison />} />

        <Route path="adaptive" element={<AdaptivePrioritization />} />
        <Route path="experiments" element={<Experiments />} />

        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

export default App;
