import { API_BASE_URL } from './config.js';

export const API_ORIGIN = API_BASE_URL.replace(/\/api\/?$/, '');

export function apiAssetUrl(path) {
  if (!path) return '';
  if (/^https?:\/\//i.test(path)) return path;
  return `${API_ORIGIN}${path.startsWith('/') ? path : `/${path}`}`;
}

export function datasetDownloadUrl(datasetId, versionId = '') {
  const query = versionId ? `?version_id=${encodeURIComponent(versionId)}` : '';
  return `${API_BASE_URL}/datasets/${encodeURIComponent(datasetId)}/download${query}`;
}
