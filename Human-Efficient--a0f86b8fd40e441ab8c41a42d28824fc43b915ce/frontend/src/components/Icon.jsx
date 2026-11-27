// Minimal line-icon set for the sidebar. Deliberately not pulling in an
// icon library dependency for a dozen glyphs — each is a small inline
// SVG that inherits color via currentColor/stroke.

const base = {
  width: 18,
  height: 18,
  viewBox: '0 0 24 24',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.75,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
};

const icons = {
  dashboard: (
    <>
      <rect x="3" y="3" width="7" height="9" rx="1.2" />
      <rect x="14" y="3" width="7" height="5" rx="1.2" />
      <rect x="14" y="12" width="7" height="9" rx="1.2" />
      <rect x="3" y="16" width="7" height="5" rx="1.2" />
    </>
  ),
  datasets: (
    <>
      <ellipse cx="12" cy="5.5" rx="8" ry="2.5" />
      <path d="M4 5.5V18.5C4 19.88 7.58 21 12 21C16.42 21 20 19.88 20 18.5V5.5" />
      <path d="M4 12C4 13.38 7.58 14.5 12 14.5C16.42 14.5 20 13.38 20 12" />
    </>
  ),
  upload: (
    <>
      <path d="M12 16V4" />
      <path d="M7 9L12 4L17 9" />
      <path d="M4 16V18.5C4 19.88 5.12 21 6.5 21H17.5C18.88 21 20 19.88 20 18.5V16" />
    </>
  ),
  samples: (
    <>
      <rect x="3" y="3" width="18" height="18" rx="2" />
      <path d="M3 15L8.5 10.5L12.5 14L21 7" />
      <circle cx="16.5" cy="6.5" r="1.4" fill="currentColor" stroke="none" />
    </>
  ),
  queue: (
    <>
      <path d="M4 6H20" />
      <path d="M4 12H20" />
      <path d="M4 18H14" />
      <circle cx="19" cy="18" r="2" />
    </>
  ),
  history: (
    <>
      <path d="M3 12a9 9 0 1 0 3-6.7" />
      <path d="M3 4v4.5H7.5" />
      <path d="M12 8v4.5l3 2" />
    </>
  ),
  provenance: (
    <>
      <circle cx="12" cy="4" r="1.8" />
      <circle cx="12" cy="12" r="1.8" />
      <circle cx="12" cy="20" r="1.8" />
      <path d="M12 5.8V10.2" />
      <path d="M12 13.8V18.2" />
    </>
  ),
  models: (
    <>
      <path d="M12 3L20 7.5V16.5L12 21L4 16.5V7.5L12 3Z" />
      <path d="M12 3V12" />
      <path d="M20 7.5L12 12L4 7.5" />
      <path d="M12 12V21" />
    </>
  ),
  evaluation: (
    <>
      <path d="M4 20V10" />
      <path d="M11 20V4" />
      <path d="M18 20V13" />
      <path d="M2 20H22" />
    </>
  ),
  comparison: (
    <>
      <path d="M8 3V21" />
      <path d="M16 3V21" />
      <path d="M3 7H8" />
      <path d="M16 7H21" />
      <path d="M3 17H8" />
      <path d="M16 17H21" />
    </>
  ),
  adaptive: (
    <>
      <path d="M4 12a8 8 0 0 1 14.5-4.6" />
      <path d="M20 12a8 8 0 0 1-14.5 4.6" />
      <path d="M17 4v3.4H13.6" />
      <path d="M7 20v-3.4h3.4" />
    </>
  ),
  experiments: (
    <>
      <path d="M9 3H15" />
      <path d="M10 3V9.5L4.5 18.5C4 19.4 4.6 20.5 5.6 20.5H18.4C19.4 20.5 20 19.4 19.5 18.5L14 9.5V3" />
      <path d="M7.5 15H16.5" />
    </>
  ),
};

export default function Icon({ name, size = 18 }) {
  const shape = icons[name];
  if (!shape) return null;
  return (
    <svg {...base} width={size} height={size} aria-hidden="true">
      {shape}
    </svg>
  );
}
