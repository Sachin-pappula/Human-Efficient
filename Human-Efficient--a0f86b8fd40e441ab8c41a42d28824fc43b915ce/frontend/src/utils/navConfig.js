// Single source of truth for sidebar structure. The Sidebar component
// only renders this — it doesn't know the route list itself, so adding
// a page later means editing this file, not the layout component.

export const navSections = [
  {
    label: null, // ungrouped, sits above the sectioned groups
    items: [{ label: 'Dashboard', path: '/dashboard', icon: 'dashboard' }],
  },
  {
    label: 'Dataset',
    items: [
      { label: 'Datasets', path: '/datasets', icon: 'datasets' },
      { label: 'Upload Dataset', path: '/datasets/upload', icon: 'upload' },
    ],
  },
  {
    label: 'Review',
    items: [
      { label: 'Suspicious Samples', path: '/samples', icon: 'samples' },
      { label: 'Review Queue', path: '/review-queue', icon: 'queue' },
      { label: 'Review History', path: '/reviews', icon: 'history' },
      { label: 'Label Provenance', path: '/provenance', icon: 'provenance' },
    ],
  },
  {
    label: 'Models',
    items: [
      { label: 'Model Runs', path: '/models', icon: 'models' },
      { label: 'Train & Predict', path: '/train-predict', icon: 'models' },
      { label: 'Evaluation', path: '/evaluation', icon: 'evaluation' },
      { label: 'Model Comparison', path: '/comparison', icon: 'comparison' },
    ],
  },
  {
    label: 'Research',
    items: [
      { label: 'Adaptive Prioritization', path: '/adaptive', icon: 'adaptive' },
      { label: 'Experiments', path: '/experiments', icon: 'experiments' },
    ],
  },
];

// Maps a route path to a human label and its parent section, used to
// build breadcrumbs without duplicating this list a second time.
export const routeLabels = navSections
  .flatMap((section) => section.items)
  .reduce((acc, item) => {
    acc[item.path] = item.label;
    return acc;
  }, {});
