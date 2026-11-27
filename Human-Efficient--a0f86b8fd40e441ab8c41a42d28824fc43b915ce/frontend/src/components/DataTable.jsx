export default function DataTable({ columns, rows, getRowKey = (row, index) => row.id ?? index, emptyMessage = 'No records found.' }) {
  if (!rows.length) return <div className="table-empty">{emptyMessage}</div>;
  return <div className="table-wrap"><table className="data-table"><thead><tr>{columns.map((c) => <th key={c.key}>{c.label}</th>)}</tr></thead><tbody>{rows.map((row, i) => <tr key={getRowKey(row, i)}>{columns.map((c) => <td key={c.key}>{c.render ? c.render(row, i) : row[c.key]}</td>)}</tr>)}</tbody></table></div>;
}
