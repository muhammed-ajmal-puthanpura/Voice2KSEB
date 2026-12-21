"use client";

import { Filter, Search, X } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { EmptyState, ErrorState, SkeletonRows } from "@/components/States";
import { useAsync } from "@/hooks/useAsync";
import { api } from "@/lib/api";
import {
  CATEGORY_LABELS, PRIORITY_STYLES, STATUS_STYLES, formatDate, humanize,
} from "@/lib/format";
import type { ComplaintStatus, Priority } from "@/lib/types";

const STATUSES: ComplaintStatus[] = [
  "new", "acknowledged", "assigned", "in_progress", "resolved", "closed", "escalated", "cancelled",
];
const PRIORITIES: Priority[] = ["low", "medium", "high", "emergency"];

export default function ComplaintsPage() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState("");
  const [priority, setPriority] = useState("");
  const [page, setPage] = useState(1);

  const params = useMemo(
    () => ({ page, page_size: 10, search: search || undefined, status: status || undefined,
              category: category || undefined, priority: priority || undefined }),
    [page, search, status, category, priority],
  );

  const { data, error, loading, refresh } = useAsync(() => api.complaints(params), [params]);

  const clearFilters = () => {
    setSearch(""); setStatus(""); setCategory(""); setPriority(""); setPage(1);
  };
  const activeFilters = [search, status, category, priority].filter(Boolean).length;
  const totalPages = data ? Math.max(Math.ceil(data.total / data.page_size), 1) : 1;

  return (
    <div className="space-y-4">
      <div className="card p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
          <div className="flex-1">
            <label className="label" htmlFor="search">Search</label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                id="search"
                className="input pl-9"
                placeholder="Reference, location or description…"
                value={search}
                onChange={(e) => { setSearch(e.target.value); setPage(1); }}
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:w-auto">
            <div>
              <label className="label" htmlFor="status">Status</label>
              <select id="status" className="input" value={status}
                onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
                <option value="">All</option>
                {STATUSES.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="category">Category</label>
              <select id="category" className="input" value={category}
                onChange={(e) => { setCategory(e.target.value); setPage(1); }}>
                <option value="">All</option>
                {Object.entries(CATEGORY_LABELS).map(([k, v]) => (
                  <option key={k} value={k}>{v}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="priority">Priority</label>
              <select id="priority" className="input" value={priority}
                onChange={(e) => { setPriority(e.target.value); setPage(1); }}>
                <option value="">All</option>
                {PRIORITIES.map((p) => <option key={p} value={p}>{humanize(p)}</option>)}
              </select>
            </div>
          </div>
          {activeFilters > 0 && (
            <button type="button" className="btn-secondary gap-2" onClick={clearFilters}>
              <X className="h-4 w-4" /> Clear ({activeFilters})
            </button>
          )}
        </div>
      </div>

      <div className="card overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <div className="flex items-center gap-2 text-sm font-medium text-slate-700">
            <Filter className="h-4 w-4 text-slate-400" />
            {data ? `${data.total} complaint${data.total === 1 ? "" : "s"}` : "Complaints"}
          </div>
          <button type="button" className="btn-secondary" onClick={refresh} disabled={loading}>
            Refresh
          </button>
        </div>

        {loading ? (
          <SkeletonRows rows={6} />
        ) : error ? (
          <ErrorState message={error} onRetry={refresh} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState
            title="No complaints match these filters"
            description="Try clearing the filters, or place a test call from the Live Call page to create one."
          />
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr>
                    <th className="table-head">Reference</th>
                    <th className="table-head">Category</th>
                    <th className="table-head hidden md:table-cell">Location</th>
                    <th className="table-head hidden lg:table-cell">Consumer</th>
                    <th className="table-head">Priority</th>
                    <th className="table-head">Status</th>
                    <th className="table-head hidden sm:table-cell">Created</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {data.items.map((c) => (
                    <tr key={c.id} className="hover:bg-slate-50">
                      <td className="table-cell font-medium">
                        <Link href={`/dashboard/complaints/${c.complaint_reference}`} className="text-brand-700 hover:underline">
                          {c.complaint_reference}
                        </Link>
                      </td>
                      <td className="table-cell">{CATEGORY_LABELS[c.complaint_category] ?? c.complaint_category}</td>
                      <td className="table-cell hidden md:table-cell">{c.location}</td>
                      <td className="table-cell hidden lg:table-cell">{c.consumer_number ?? "—"}</td>
                      <td className="table-cell">
                        <span className={`badge ${PRIORITY_STYLES[c.priority]}`}>{humanize(c.priority)}</span>
                      </td>
                      <td className="table-cell">
                        <span className={`badge ${STATUS_STYLES[c.status]}`}>{humanize(c.status)}</span>
                      </td>
                      <td className="table-cell hidden sm:table-cell text-slate-500">{formatDate(c.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3">
              <p className="text-xs text-slate-500">
                Page {page} of {totalPages}
              </p>
              <div className="flex gap-2">
                <button type="button" className="btn-secondary" disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(p - 1, 1))}>Previous</button>
                <button type="button" className="btn-secondary" disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}>Next</button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
