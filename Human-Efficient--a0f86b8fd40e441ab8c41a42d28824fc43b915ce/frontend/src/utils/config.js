// Central configuration. During Vite development the browser talks to the same
// origin (/api) and Vite proxies that traffic to FastAPI on port 8200. This
// avoids localhost/127.0.0.1/CORS/IPv6 surprises between the browser and API.
export const API_BASE_URL = import.meta.env.DEV
  ? '/api'
  : (import.meta.env.VITE_API_BASE_URL || '/api');

export const USE_MOCK_DATA =
  (import.meta.env.VITE_USE_MOCK_DATA ?? 'false') === 'true';

export const REQUEST_TIMEOUT_MS = 30000;
// Large dataset inspection can involve uploading hundreds of MB and scanning ZIP members.
// Keep ordinary API requests short, but allow the upload/inspection workflow enough time.
export const UPLOAD_TIMEOUT_MS = 30 * 60 * 1000;
export const TRAINING_TIMEOUT_MS = 15 * 60 * 1000;
