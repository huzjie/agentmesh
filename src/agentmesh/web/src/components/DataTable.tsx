import { useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ChevronsUpDown, Search } from 'lucide-react';
import EmptyState from './EmptyState';
import { SkeletonRows } from './Loading';
import type { ReactNode } from 'react';

export type SortDirection = 'asc' | 'desc';

export interface Column<T> {
  /** Stable key; also used as the sort key when `accessor` is omitted. */
  key: string;
  header: ReactNode;
  /** Cell renderer. Defaults to `String(row[key])`. */
  render?: (row: T, index: number) => ReactNode;
  /** Value used for sorting/filtering. Defaults to `row[key]`. */
  accessor?: (row: T) => string | number | boolean | null | undefined;
  sortable?: boolean;
  align?: 'left' | 'center' | 'right';
  /** Extra classes for the `<td>`. */
  className?: string;
  /** Extra classes for the `<th>`. */
  headerClassName?: string;
  width?: string;
}

interface DataTableProps<T> {
  columns: Column<T>[];
  rows: T[];
  /** Unique row key. */
  rowKey: (row: T, index: number) => string;
  loading?: boolean;
  onRowClick?: (row: T) => void;
  /** Render a search box that filters across all accessor values. */
  searchable?: boolean;
  searchPlaceholder?: string;
  /** Initial sort column key. */
  initialSortKey?: string;
  initialSortDirection?: SortDirection;
  emptyTitle?: string;
  emptyDescription?: string;
  className?: string;
}

const alignClasses = {
  left: 'text-left',
  center: 'text-center',
  right: 'text-right',
} as const;

function defaultAccessor<T>(row: T, key: string): string | number | boolean | null | undefined {
  const value = (row as Record<string, unknown>)[key];
  if (value === null || value === undefined) return value;
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return value;
  }
  return String(value);
}

function compare(
  a: string | number | boolean | null | undefined,
  b: string | number | boolean | null | undefined,
): number {
  if (a === b) return 0;
  if (a === null || a === undefined) return 1;
  if (b === null || b === undefined) return -1;
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b), undefined, { numeric: true });
}

/** Generic, sortable, optionally searchable table. */
export default function DataTable<T>({
  columns,
  rows,
  rowKey,
  loading = false,
  onRowClick,
  searchable = false,
  searchPlaceholder = 'Search...',
  initialSortKey,
  initialSortDirection = 'asc',
  emptyTitle = 'No data',
  emptyDescription,
  className = '',
}: DataTableProps<T>) {
  const [sortKey, setSortKey] = useState<string | null>(initialSortKey ?? null);
  const [sortDirection, setSortDirection] = useState<SortDirection>(initialSortDirection);
  const [search, setSearch] = useState('');

  const valueOf = useMemo(() => {
    const map = new Map<string, (row: T) => string | number | boolean | null | undefined>();
    for (const column of columns) {
      map.set(column.key, column.accessor ?? (row => defaultAccessor(row, column.key)));
    }
    return map;
  }, [columns]);

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    if (!needle) return rows;

    return rows.filter(row =>
      columns.some(column => {
        const value = valueOf.get(column.key)?.(row);
        return value !== null && value !== undefined && String(value).toLowerCase().includes(needle);
      }),
    );
  }, [rows, columns, search, valueOf]);

  const sorted = useMemo(() => {
    if (!sortKey) return filtered;
    const getValue = valueOf.get(sortKey);
    if (!getValue) return filtered;

    const factor = sortDirection === 'asc' ? 1 : -1;
    return [...filtered].sort((a, b) => compare(getValue(a), getValue(b)) * factor);
  }, [filtered, sortKey, sortDirection, valueOf]);

  function toggleSort(column: Column<T>) {
    if (column.sortable === false) return;
    if (sortKey === column.key) {
      setSortDirection(prev => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(column.key);
      setSortDirection('asc');
    }
  }

  return (
    <div
      className={`bg-white dark:bg-gray-900 rounded-xl border border-gray-200 dark:border-gray-800 overflow-hidden ${className}`}
    >
      {searchable && (
        <div className="px-4 py-3 border-b border-gray-200 dark:border-gray-800">
          <div className="relative max-w-sm">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              type="text"
              value={search}
              onChange={event => setSearch(event.target.value)}
              placeholder={searchPlaceholder}
              className="w-full pl-9 pr-3 py-2 bg-gray-50 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg text-sm text-gray-900 dark:text-gray-100 placeholder-gray-400 focus:border-primary-400 focus:ring-1 focus:ring-primary-400 outline-none"
            />
          </div>
        </div>
      )}

      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr className="border-b border-gray-200 dark:border-gray-800 bg-gray-50 dark:bg-gray-800/50">
              {columns.map(column => {
                const isSorted = sortKey === column.key;
                const sortable = column.sortable !== false;

                return (
                  <th
                    key={column.key}
                    style={column.width ? { width: column.width } : undefined}
                    className={`px-6 py-3 text-sm font-medium text-gray-600 dark:text-gray-400 ${
                      alignClasses[column.align ?? 'left']
                    } ${column.headerClassName ?? ''}`}
                  >
                    {sortable ? (
                      <button
                        onClick={() => toggleSort(column)}
                        className="inline-flex items-center gap-1.5 hover:text-gray-900 dark:hover:text-gray-200 transition-colors"
                      >
                        {column.header}
                        {isSorted ? (
                          sortDirection === 'asc' ? (
                            <ArrowUp className="w-3.5 h-3.5 text-primary-500" />
                          ) : (
                            <ArrowDown className="w-3.5 h-3.5 text-primary-500" />
                          )
                        ) : (
                          <ChevronsUpDown className="w-3.5 h-3.5 text-gray-300 dark:text-gray-600" />
                        )}
                      </button>
                    ) : (
                      column.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>

          <tbody>
            {loading && <SkeletonRows rows={5} columns={columns.length} />}

            {!loading &&
              sorted.map((row, index) => (
                <tr
                  key={rowKey(row, index)}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  className={`border-b border-gray-100 dark:border-gray-800 hover:bg-gray-50 dark:hover:bg-gray-800/30 transition-colors ${
                    onRowClick ? 'cursor-pointer' : ''
                  }`}
                >
                  {columns.map(column => (
                    <td
                      key={column.key}
                      className={`px-6 py-4 text-sm text-gray-700 dark:text-gray-300 ${
                        alignClasses[column.align ?? 'left']
                      } ${column.className ?? ''}`}
                    >
                      {column.render
                        ? column.render(row, index)
                        : String(valueOf.get(column.key)?.(row) ?? '—')}
                    </td>
                  ))}
                </tr>
              ))}

            {!loading && sorted.length === 0 && (
              <tr>
                <td colSpan={columns.length}>
                  <EmptyState
                    compact
                    title={search ? 'No matching rows' : emptyTitle}
                    description={
                      search ? `Nothing matched “${search}”.` : emptyDescription
                    }
                  />
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
