"use client";

import { ArrowLeft, CheckCircle2, Clock } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { ErrorState, LoadingState } from "@/components/States";
import { useAsync } from "@/hooks/useAsync";
import { api } from "@/lib/api";
import {
  CATEGORY_LABELS, PRIORITY_STYLES, STATUS_STYLES, formatDate, humanize,
} from "@/lib/format";
import type { ComplaintStatus } from "@/lib/types";

const EDITABLE: ComplaintStatus[] = [
  "acknowledged", "assigned", "in_progress", "resolved", "closed", "escalated", "cancelled",
];

export default function ComplaintDetailPage() {
  const params = useParams<{ reference: string }>();
  const reference = decodeURIComponent(params.reference);

  const detail = useAsync(() => api.complaint(reference), [reference]);
  const history = useAsync(() => api.complaintHistory(reference), [reference]);

  const [status, setStatus] = useState<ComplaintStatus | "">("");
  const [remarks, setRemarks] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [saveErr, setSaveErr] = useState<string | null>(null);

  if (detail.loading) return <LoadingState label="Loading complaint…" />;
  if (detail.error || !detail.data)
    return <ErrorState message={detail.error ?? "Complaint not found"} onRetry={detail.refresh} />;

  const c = detail.data;

  async function save() {
    if (!status) return;
    setSaving(true);
    setSaveErr(null);
    setSaveMsg(null);
    try {
      await api.updateComplaintStatus(reference, status, remarks);
      setSaveMsg("Status updated successfully.");
      setRemarks("");
      setStatus("");
      detail.refresh();
      history.refresh();
    } catch (err) {
      setSaveErr(err instanceof Error ? err.message : "Update failed");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-4">
      <Link href="/dashboard/complaints" className="inline-flex items-center gap-2 text-sm text-slate-600 hover:text-slate-900">
        <ArrowLeft className="h-4 w-4" /> Back to complaints
      </Link>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card p-5 lg:col-span-2">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Complaint</p>
              <h2 className="mt-1 font-mono text-lg font-semibold text-slate-900">{c.complaint_reference}</h2>
            </div>
            <div className="flex gap-2">
              <span className={`badge ${PRIORITY_STYLES[c.priority]}`}>{humanize(c.priority)}</span>
              <span className={`badge ${STATUS_STYLES[c.status]}`}>{humanize(c.status)}</span>
            </div>
          </div>

          <dl className="mt-6 grid gap-x-6 gap-y-5 sm:grid-cols-2">
            <Field label="Category" value={CATEGORY_LABELS[c.complaint_category] ?? c.complaint_category} />
            <Field label="Section office" value={c.section_office} />
            <Field label="Location" value={c.location} />
            <Field label="Affects multiple households" value={c.affects_multiple_households ? "Yes" : "No"} />
            <Field label="Consumer number" value={c.consumer_number ?? "—"} />
            <Field label="Consumer name" value={c.consumer_name ?? "—"} />
            <Field label="Created" value={formatDate(c.created_at)} />
            <Field label="Last updated" value={formatDate(c.updated_at)} />
            <Field label="Resolved" value={formatDate(c.resolved_at)} />
          </dl>

          <div className="mt-6">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Description</p>
            <p className="mt-1.5 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
              {c.complaint_description}
            </p>
          </div>

          {c.resolution_remarks && (
            <div className="mt-4">
              <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Resolution remarks</p>
              <p className="mt-1.5 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
                {c.resolution_remarks}
              </p>
            </div>
          )}
        </div>

        <div className="space-y-4">
          <div className="card p-5">
            <h3 className="text-sm font-semibold text-slate-900">Update status</h3>
            <p className="mt-1 text-xs text-slate-500">Changes are written to complaint history.</p>

            <div className="mt-4 space-y-3">
              <div>
                <label className="label" htmlFor="new-status">New status</label>
                <select id="new-status" className="input" value={status}
                  onChange={(e) => setStatus(e.target.value as ComplaintStatus)}>
                  <option value="">Select…</option>
                  {EDITABLE.map((s) => <option key={s} value={s}>{humanize(s)}</option>)}
                </select>
              </div>
              <div>
                <label className="label" htmlFor="remarks">Remarks</label>
                <textarea id="remarks" className="input min-h-[84px]" value={remarks}
                  onChange={(e) => setRemarks(e.target.value)}
                  placeholder="Optional note for the audit trail" />
              </div>

              {saveMsg && <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{saveMsg}</p>}
              {saveErr && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{saveErr}</p>}

              <button type="button" className="btn-primary w-full" onClick={save}
                disabled={!status || saving}>
                {saving ? "Saving…" : "Save update"}
              </button>
            </div>
          </div>

          <div className="card p-5">
            <h3 className="mb-3 text-sm font-semibold text-slate-900">History</h3>
            {history.loading ? (
              <div className="space-y-2">
                <div className="skeleton h-4 w-full" />
                <div className="skeleton h-4 w-3/4" />
              </div>
            ) : history.error ? (
              <p className="text-sm text-red-600">{history.error}</p>
            ) : !history.data?.length ? (
              <p className="text-sm text-slate-500">No history entries.</p>
            ) : (
              <ol className="space-y-3">
                {history.data.map((h, i) => (
                  <li key={i} className="flex gap-3">
                    <div className="mt-0.5">
                      {h.new_status === "resolved" || h.new_status === "closed" ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                      ) : (
                        <Clock className="h-4 w-4 text-slate-400" />
                      )}
                    </div>
                    <div className="min-w-0">
                      <p className="text-sm text-slate-800">
                        {h.previous_status ? `${humanize(h.previous_status)} → ` : ""}
                        <span className="font-medium">{humanize(h.new_status)}</span>
                      </p>
                      <p className="text-xs text-slate-400">{formatDate(h.changed_at)}</p>
                      {h.remarks && <p className="mt-0.5 text-xs text-slate-500">{h.remarks}</p>}
                    </div>
                  </li>
                ))}
              </ol>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs font-medium uppercase tracking-wide text-slate-400">{label}</dt>
      <dd className="mt-0.5 text-sm text-slate-800">{value}</dd>
    </div>
  );
}
