import type { ComplaintStatus, Priority } from "./types";

export const STATUS_STYLES: Record<ComplaintStatus, string> = {
  new: "bg-blue-100 text-blue-800",
  acknowledged: "bg-sky-100 text-sky-800",
  assigned: "bg-indigo-100 text-indigo-800",
  in_progress: "bg-amber-100 text-amber-800",
  resolved: "bg-emerald-100 text-emerald-800",
  closed: "bg-slate-200 text-slate-700",
  escalated: "bg-rose-100 text-rose-800",
  cancelled: "bg-slate-100 text-slate-500",
};

export const PRIORITY_STYLES: Record<Priority, string> = {
  low: "bg-slate-100 text-slate-600",
  medium: "bg-sky-100 text-sky-700",
  high: "bg-orange-100 text-orange-700",
  emergency: "bg-red-100 text-red-700",
};

export const CATEGORY_LABELS: Record<string, string> = {
  power_failure: "Power failure",
  low_voltage: "Low voltage",
  transformer_issue: "Transformer",
  damaged_equipment: "Damaged equipment",
  fallen_wire: "Fallen wire",
  pole_damage: "Pole damage",
  sparking: "Sparking",
  billing: "Billing",
  meter: "Meter",
  new_connection: "New connection",
  other: "Other",
};

export function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-IN", {
    day: "2-digit", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

export const LANG_LABELS: Record<string, string> = {
  ml: "Malayalam",
  en: "English",
  mixed: "Manglish",
};
