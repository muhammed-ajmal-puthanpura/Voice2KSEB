"use client";

import {
  Activity, CheckCircle2, Clock, Headphones, ScrollText, TrendingUp,
} from "lucide-react";
import Link from "next/link";

import { CategoryChart, StatusDonut, TrendChart } from "@/components/Charts";
import { StatCard } from "@/components/StatCard";
import { ErrorState, SkeletonRows } from "@/components/States";
import { useAsync } from "@/hooks/useAsync";
import { api } from "@/lib/api";
import { formatDuration } from "@/lib/format";

export default function OverviewPage() {
  const { data, error, loading, refresh } = useAsync(() => api.stats(14), []);

  if (loading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="card h-[104px] p-5">
            <div className="skeleton h-3 w-24" />
            <div className="skeleton mt-3 h-6 w-16" />
          </div>
        ))}
        <div className="card sm:col-span-2 xl:col-span-4"><SkeletonRows /></div>
      </div>
    );
  }

  if (error || !data) return <ErrorState message={error ?? "No data"} onRetry={refresh} />;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Total complaints" value={data.total_complaints} icon={ScrollText} tone="brand" />
        <StatCard
          label="Pending"
          value={data.pending_complaints}
          hint="Awaiting action"
          icon={Clock}
          tone="amber"
        />
        <StatCard
          label="Resolved"
          value={data.resolved_complaints}
          hint={`${data.complaint_success_rate}% of calls completed`}
          icon={CheckCircle2}
          tone="emerald"
        />
        <StatCard
          label="Active calls now"
          value={data.active_calls}
          hint={`${data.calls_last_7_days} calls in 7 days`}
          icon={Headphones}
          tone="rose"
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card p-5 lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Daily complaint trend</h2>
              <p className="text-xs text-slate-500">New complaints registered per day</p>
            </div>
            <span className="badge bg-slate-100 text-slate-600">Last 14 days</span>
          </div>
          <TrendChart data={data.daily_trend} label="Complaints" />
        </div>

        <div className="card p-5">
          <h2 className="mb-4 text-sm font-semibold text-slate-900">Complaint status</h2>
          <StatusDonut
            pending={data.pending_complaints}
            resolved={data.resolved_complaints}
            other={Math.max(
              data.total_complaints - data.pending_complaints - data.resolved_complaints,
              0,
            )}
          />
        </div>

        <div className="card p-5 lg:col-span-2">
          <h2 className="mb-4 text-sm font-semibold text-slate-900">Complaints by category</h2>
          <CategoryChart data={data.complaints_by_category} />
        </div>

        <div className="card flex flex-col justify-between p-5">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Operations</h2>
            <p className="mt-1 text-xs text-slate-500">Live call handling metrics</p>
          </div>
          <dl className="mt-5 space-y-4">
            <div className="flex items-center justify-between">
              <dt className="flex items-center gap-2 text-sm text-slate-600">
                <Activity className="h-4 w-4 text-brand-600" /> Average call duration
              </dt>
              <dd className="text-sm font-semibold text-slate-900">
                {formatDuration(data.avg_call_duration_seconds)}
              </dd>
            </div>
            <div className="flex items-center justify-between">
              <dt className="flex items-center gap-2 text-sm text-slate-600">
                <TrendingUp className="h-4 w-4 text-emerald-600" /> Resolution trend
              </dt>
              <dd className="text-sm font-semibold text-slate-900">
                {data.resolution_trend.reduce((a, b) => a + b.count, 0)} resolved
              </dd>
            </div>
          </dl>
          <Link href="/dashboard/complaints" className="btn-secondary mt-6 w-full">
            View all complaints
          </Link>
        </div>
      </div>
    </div>
  );
}
