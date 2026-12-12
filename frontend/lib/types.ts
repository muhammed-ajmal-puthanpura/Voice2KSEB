export type ComplaintStatus =
  | "new" | "acknowledged" | "assigned" | "in_progress"
  | "resolved" | "closed" | "escalated" | "cancelled";

export type Priority = "low" | "medium" | "high" | "emergency";

export interface Admin {
  id: number;
  email: string;
  full_name: string;
  role: string;
}

export interface Complaint {
  id: number;
  complaint_reference: string;
  complaint_category: string;
  complaint_description: string;
  location: string;
  affects_multiple_households: boolean;
  priority: Priority;
  status: ComplaintStatus;
  section_office: string;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
  resolution_remarks: string | null;
  consumer_number: string | null;
  consumer_name: string | null;
}

export interface PaginatedComplaints {
  items: Complaint[];
  total: number;
  page: number;
  page_size: number;
}

export interface ComplaintHistoryItem {
  previous_status: string | null;
  new_status: string;
  changed_at: string;
  remarks: string | null;
}

export interface CallSession {
  id: number;
  call_reference: string;
  caller_number: string;
  detected_language: string | null;
  call_start_time: string;
  call_end_time: string | null;
  call_status: "in_progress" | "completed" | "failed" | "abandoned";
  outcome: string | null;
  duration_seconds: number | null;
  channel: string;
}

export interface DashboardStats {
  total_complaints: number;
  pending_complaints: number;
  resolved_complaints: number;
  active_calls: number;
  avg_call_duration_seconds: number;
  complaints_by_category: Record<string, number>;
  daily_trend: { date: string; count: number }[];
  resolution_trend: { date: string; count: number }[];
  calls_last_7_days: number;
  complaint_success_rate: number;
}

export interface IntegrationStatus {
  sarvam: "live" | "mock";
  twilio: "live" | "mock";
  llm: "live" | "mock";
  database: string;
}

export interface CallStartResponse {
  call_reference: string;
  greeting: string;
  language: string;
  websocket_url: string;
}
