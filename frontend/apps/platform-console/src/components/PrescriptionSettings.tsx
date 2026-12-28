import { useEffect, useState } from "react";

type Settings = {
  tenant_id: string;
  revision: number;
  active: boolean;
  requested: boolean;
  enabled: boolean;
};

type Props = {
  tenantId: string;
  request: (path: string, init?: RequestInit) => Promise<Response>;
};

export default function PrescriptionSettings({ tenantId, request }: Props) {
  const [settings, setSettings] = useState<Settings>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const path = `/api/v1/tenants/${tenantId}/prescriptions`;

  async function sync(current?: Settings, signal?: AbortSignal) {
    setBusy(true);
    setError("");
    try {
      const response = await request(path, current ? {
        method: "PUT",
        body: JSON.stringify({ requested: !current.requested, revision: current.revision }),
      } : { signal, cache: "no-store" });
      if (signal?.aborted) return;
      if (response.status === 409) {
        setError("Tenant settings changed. Reload to see the latest status.");
        return;
      }
      if (!response.ok) throw new Error();
      const data: Settings = await response.json();
      if (data.tenant_id !== tenantId) throw new Error();
      setSettings(data);
    } catch {
      if (!signal?.aborted) setError("Could not confirm the prescription setting. Reload to check.");
    } finally {
      if (!signal?.aborted) setBusy(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void sync(undefined, controller.signal);
    return () => controller.abort();
  }, [tenantId]);

  const status = settings?.enabled ? "Cleared" : settings?.requested ? "Requested" : "Off";
  return (
    <section className="rx-settings" aria-labelledby="rx-title" aria-busy={busy}>
      <div>
        <h3 id="rx-title">Prescription management
          {settings && !error && <span aria-live="polite">{status}</span>}
        </h3>
        {error ? <p role="alert">{error}</p> : <p>
          {!settings ? "Loading preference..." :
            !settings.active ? "Requests require an active tenant." :
            settings.enabled ? "Tenant clearance recorded. Document access is managed separately." :
            settings.requested ? "Request saved. Uploads and sales remain off pending separate clearance." :
            "Request access for this tenant. This does not enable uploads or restricted sales."}
        </p>}
      </div>
      {error ? <button className="secondary-button compact" onClick={() => void sync()}>Reload</button>
        : settings && (settings.active || settings.requested) && (
          <button className="secondary-button compact" disabled={busy} onClick={() => void sync(settings)}>
            {busy ? "Saving..." : settings.enabled ? "Disable" : settings.requested ? "Withdraw request" : "Request access"}
          </button>
        )}
    </section>
  );
}
