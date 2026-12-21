"use client";

import { CheckCircle2, Database, FlaskConical, Radio, Server, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";

interface Health {
  status: string;
  app: string;
  version: string;
  environment: string;
  database: string;
  integrations: Record<string, string>;
}

export default function SettingsPage() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/health")
      .then((r) => r.json())
      .then(setHealth)
      .catch(() => setError("Backend unreachable. Is the API running on port 8000?"));
  }, []);

  return (
    <div className="space-y-4">
      <div className="card p-5">
        <div className="flex items-center gap-2">
          <Server className="h-4 w-4 text-slate-400" />
          <h2 className="text-sm font-semibold text-slate-900">System status</h2>
        </div>

        {error ? (
          <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>
        ) : !health ? (
          <div className="mt-4 space-y-2">
            <div className="skeleton h-4 w-40" />
            <div className="skeleton h-4 w-56" />
          </div>
        ) : (
          <>
            <dl className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Item label="API" value={health.status} ok={health.status === "ok"} />
              <Item label="Version" value={health.version} />
              <Item label="Environment" value={health.environment} />
              <Item
                label="Database"
                value={health.database}
                ok={health.database === "ok"}
                icon={Database}
              />
            </dl>

            <h3 className="mt-6 text-xs font-semibold uppercase tracking-wide text-slate-400">
              Integrations
            </h3>
            <div className="mt-2 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {Object.entries(health.integrations).map(([key, value]) => {
                const live = value === "live";
                return (
                  <div key={key} className="rounded-lg border border-slate-200 p-3">
                    <p className="text-xs font-medium uppercase tracking-wide text-slate-400">
                      {key.replace(/_/g, " ")}
                    </p>
                    <div className="mt-1.5 flex items-center gap-1.5">
                      {live ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                      ) : (
                        <FlaskConical className="h-4 w-4 text-amber-600" />
                      )}
                      <span className={live ? "text-sm font-medium text-emerald-700" : "text-sm font-medium text-amber-700"}>
                        {live ? "Live" : "Mock"}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        )}
      </div>

      <div className="card p-5">
        <div className="flex items-start gap-2.5">
          <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div className="text-sm text-slate-600">
            <p className="font-medium text-slate-900">Mocks are labelled, never hidden</p>
            <p className="mt-1">
              Without <code className="rounded bg-slate-100 px-1">SARVAM_API_KEY</code>, speech
              recognition is scripted and speech synthesis returns a test tone. Without Twilio
              credentials the phone line is unavailable and only the browser simulator works. No
              mock ever reports a fabricated success.
            </p>
          </div>
        </div>
      </div>

      <div className="card p-5">
        <div className="flex items-start gap-2.5">
          <Radio className="mt-0.5 h-4 w-4 shrink-0 text-brand-600" />
          <div className="text-sm text-slate-600">
            <p className="font-medium text-slate-900">Data &amp; privacy</p>
            <p className="mt-1">
              Call transcripts are not persisted — only sanitised conversation events and call
              metadata. Every demo consumer record is fictional.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

function Item({
  label, value, ok, icon: Icon,
}: {
  label: string;
  value: string;
  ok?: boolean;
  icon?: React.ComponentType<{ className?: string }>;
}) {
  return (
    <div>
      <dt className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-slate-400">
        {Icon && <Icon className="h-3.5 w-3.5" />}
        {label}
      </dt>
      <dd className={`mt-0.5 text-sm font-medium ${ok === false ? "text-red-600" : "text-slate-800"}`}>
        {value}
      </dd>
    </div>
  );
}
