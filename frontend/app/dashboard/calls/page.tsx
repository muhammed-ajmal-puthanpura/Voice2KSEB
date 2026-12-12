"use client";

import { Headphones } from "lucide-react";

import { EmptyState, ErrorState, SkeletonRows } from "@/components/States";
import { useAsync } from "@/hooks/useAsync";
import { api } from "@/lib/api";
import { LANG_LABELS, formatDate, formatDuration, humanize } from "@/lib/format";

const CALL_BADGE: Record<string, string> = {
  in_progress: "bg-amber-100 text-amber-800",
  completed: "bg-emerald-100 text-emerald-800",
  failed: "bg-red-100 text-red-800",
  abandoned: "bg-slate-100 text-slate-600",
};

export default function CallsPage() {
  const { data, error, loading, refresh } = useAsync(() => api.calls(100), []);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Call monitoring</h2>
          <p className="text-xs text-slate-500">
            Transcripts are not stored. Only call metadata is retained.
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={refresh} disabled={loading}>
          Refresh
        </button>
      </div>

      <div className="card overflow-hidden">
        {loading ? (
          <SkeletonRows rows={8} />
        ) : error ? (
          <ErrorState message={error} onRetry={refresh} />
        ) : !data?.length ? (
          <EmptyState
            icon
            title="No calls recorded yet"
            description="Place a test call from the Live Call page, or configure Twilio to receive real calls."
            action={<Headphones className="h-5 w-5 text-slate-300" />}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr>
                  <th className="table-head">Call reference</th>
                  <th className="table-head hidden sm:table-cell">Caller</th>
                  <th className="table-head">Channel</th>
                  <th className="table-head">Language</th>
                  <th className="table-head">Duration</th>
                  <th className="table-head">Status</th>
                  <th className="table-head hidden md:table-cell">Outcome</th>
                  <th className="table-head hidden lg:table-cell">Started</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {data.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50">
                    <td className="table-cell font-mono text-xs">{c.call_reference}</td>
                    <td className="table-cell hidden sm:table-cell">{c.caller_number}</td>
                    <td className="table-cell capitalize">{c.channel}</td>
                    <td className="table-cell">{c.detected_language ? LANG_LABELS[c.detected_language] ?? c.detected_language : "—"}</td>
                    <td className="table-cell">{formatDuration(c.duration_seconds)}</td>
                    <td className="table-cell">
                      <span className={`badge ${CALL_BADGE[c.call_status] ?? "bg-slate-100 text-slate-600"}`}>
                        {humanize(c.call_status)}
                      </span>
                    </td>
                    <td className="table-cell hidden md:table-cell">{humanize(c.outcome)}</td>
                    <td className="table-cell hidden lg:table-cell text-slate-500">
                      {formatDate(c.call_start_time)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
