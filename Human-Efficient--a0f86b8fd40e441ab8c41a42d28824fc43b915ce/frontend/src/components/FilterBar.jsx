export default function FilterBar({ search, onSearch, filters = [], actions }) {
  return <div className="filter-bar"><input className="input input-search" value={search ?? ''} onChange={(e) => onSearch?.(e.target.value)} placeholder="Search…" />{filters.map((f) => <select key={f.name} className="input" value={f.value} onChange={(e) => f.onChange(e.target.value)}><option value="all">{f.label}: All</option>{f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>)}{actions && <div className="filter-actions">{actions}</div>}</div>;
}
