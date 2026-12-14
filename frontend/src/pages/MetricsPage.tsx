import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { deviceLabel, formatCtr, formatDate, formatNumber, formatPosition, formatWhen, propertyTypeLabel } from "../lib/format";
import type { Domain, IntegrationStatus, Metrics, Property, SyncJob } from "../lib/types";
import { useProject } from "../components/Layout";
import { Empty, ErrorNote, Loading } from "../components/States";

const groups = [
  ["date", "Data"],
  ["page", "Página"],
  ["query", "Consulta"],
  ["country", "País"],
  ["device", "Dispositivo"],
];

export function MetricsPage() {
  const projectId = useProject();
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [properties, setProperties] = useState<Property[]>([]);
  const [propertyId, setPropertyId] = useState("");
  const [group, setGroup] = useState("date");
  const [country, setCountry] = useState("");
  const [device, setDevice] = useState("");
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [domains, setDomains] = useState<Domain[]>([]);
  const [linkDomainId, setLinkDomainId] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [loading, setLoading] = useState(true);

  async function loadProperties() {
    const [nextStatus, nextProperties] = await Promise.all([
      api<IntegrationStatus>("/api/integrations/google/status"),
      api<Property[]>("/api/search-console/properties"),
    ]);
    setStatus(nextStatus);
    setProperties(nextProperties);
    setPropertyId((current) => current || nextProperties[0]?.id || "");
  }

  useEffect(() => {
    setLoading(true);
    loadProperties()
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!projectId) return;
    api<Domain[]>(`/api/projects/${projectId}/domains`).then(setDomains).catch(() => setDomains([]));
  }, [projectId]);

  useEffect(() => {
    if (!propertyId) return;
    const params = new URLSearchParams({ group, limit: "100" });
    if (country) params.set("country", country);
    if (device) params.set("device", device);
    api<Metrics>(`/api/search-console/properties/${propertyId}/metrics?${params}`)
      .then(setMetrics)
      .catch((err: Error) => setError(err.message));
  }, [propertyId, group, country, device]);

  async function sync() {
    setError("");
    setInfo("Sincronização enfileirada.");
    try {
      const job = await api<SyncJob>(`/api/search-console/properties/${propertyId}/sync`, { method: "POST", body: "{}" });
      const finished = await waitForJob(job.id);
      setInfo(finished.status === "succeeded" ? `Coleta concluída: ${finished.rows_upserted} linhas.` : finished.error_message || "A coleta falhou.");
      await loadProperties();
      const params = new URLSearchParams({ group, limit: "100" });
      setMetrics(await api<Metrics>(`/api/search-console/properties/${propertyId}/metrics?${params}`));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha na sincronização.");
    }
  }

  async function link() {
    await api(`/api/search-console/properties/${propertyId}/links`, {
      method: "POST",
      body: JSON.stringify({ domain_id: linkDomainId }),
    });
    await loadProperties();
  }

  if (loading) return <Loading />;
  if (status && !status.gsc_connected) {
    return <Empty title="Search Console desconectado" body="Não há métricas para mostrar. Conecte uma conta na tela de integrações. Esta tela não preenche números de demonstração." />;
  }

  const property = properties.find((item) => item.id === propertyId);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-4xl">Métricas</h1>
          <p className="mt-2 text-sm text-[#5f574e]">Cliques, impressões, CTR e posição média. A posição média não é a posição pontual de uma SERP.</p>
        </div>
        <button className="rounded-full bg-pine px-4 py-2 text-paper" onClick={sync} disabled={!propertyId}>Sincronizar</button>
      </div>
      {error && <ErrorNote message={error} />}
      {info && <p className="text-sm">{info}</p>}
      {properties.length === 0 ? <Empty title="Nenhuma propriedade" body="Importe as propriedades autorizadas na tela de integrações." /> : (
        <>
          <div className="flex flex-wrap gap-3">
            <select className="rounded-full border border-line bg-card px-3 py-2" value={propertyId} onChange={(e) => setPropertyId(e.target.value)}>
              {properties.map((item) => <option key={item.id} value={item.id}>{item.site_url}</option>)}
            </select>
            <select className="rounded-full border border-line bg-card px-3 py-2" value={group} onChange={(e) => setGroup(e.target.value)}>
              {groups.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
            <input className="w-24 rounded-full border border-line bg-card px-3 py-2" placeholder="BRA" value={country} onChange={(e) => setCountry(e.target.value.toUpperCase())} />
            <select className="rounded-full border border-line bg-card px-3 py-2" value={device} onChange={(e) => setDevice(e.target.value)}>
              <option value="">Dispositivo</option>
              <option value="DESKTOP">Desktop</option>
              <option value="MOBILE">Celular</option>
              <option value="TABLET">Tablet</option>
            </select>
          </div>
          {property && (
            <p className="text-sm text-[#5f574e]">
              <span className="rounded-full bg-[#e7f3ee] px-2 py-1 text-pine">{propertyTypeLabel[property.property_type]}</span>
              <span className="ml-2 font-mono text-xs">{property.site_url}</span>
              <span className="ml-2">Última coleta: {formatWhen(property.last_successful_sync_at)}</span>
            </p>
          )}
          <form className="flex flex-wrap gap-2" onSubmit={(event) => { event.preventDefault(); link(); }}>
            <select className="rounded-full border border-line bg-card px-3 py-2" value={linkDomainId} onChange={(e) => setLinkDomainId(e.target.value)}>
              <option value="">Associar a um domínio</option>
              {domains.map((domain) => <option key={domain.id} value={domain.id}>{domain.hostname}</option>)}
            </select>
            <button className="rounded-full border border-line px-4 py-2" disabled={!linkDomainId}>Associar</button>
            {property?.linked_domains.map((domain) => (
              <button key={domain.id} type="button" className="rounded-full bg-[#efe8dc] px-3 py-2 text-sm" onClick={async () => {
                await api(`/api/search-console/properties/${propertyId}/links/${domain.id}`, { method: "DELETE" });
                await loadProperties();
              }}>{domain.hostname} · remover</button>
            ))}
          </form>
          {metrics?.includes_fresh_data && <p className="text-sm text-clay">Parte das datas ainda não foi finalizada pelo Google e pode mudar na próxima coleta.</p>}
          {metrics && !metrics.has_successful_sync && <Empty title="Sem sincronização" body="Use o botão sincronizar. Os totais só aparecem depois que a coleta terminar." />}
          {metrics?.has_successful_sync && metrics.rows.length === 0 && <Empty title="Sem linhas neste corte" body="O Google não devolveu combinações com impressões para o filtro atual." />}
          {metrics && metrics.rows.length > 0 && metrics.totals && (
            <div className="overflow-auto rounded-3xl border border-line bg-card">
              <p className="px-4 pt-4 text-sm">
                {formatNumber(metrics.totals.clicks)} cliques · {formatNumber(metrics.totals.impressions)} impressões · CTR {formatCtr(metrics.totals.ctr)} · posição média {formatPosition(metrics.totals.position)}
              </p>
              <table className="mt-3 w-full text-left text-sm">
                <thead className="text-[#6d6458]">
                  <tr>
                    <th className="px-4 py-2">Recorte</th>
                    <th className="px-4 py-2">Cliques</th>
                    <th className="px-4 py-2">Impressões</th>
                    <th className="px-4 py-2">CTR</th>
                    <th className="px-4 py-2">Posição média</th>
                  </tr>
                </thead>
                <tbody>
                  {metrics.rows.map((row, index) => (
                    <tr key={index} className="border-t border-line">
                      <td className="px-4 py-2">{labelFor(row)}</td>
                      <td className="px-4 py-2">{formatNumber(row.clicks)}</td>
                      <td className="px-4 py-2">{formatNumber(row.impressions)}</td>
                      <td className="px-4 py-2">{formatCtr(row.ctr)}</td>
                      <td className="px-4 py-2">{formatPosition(row.position)}{row.data_state === "fresh" ? " · aberto" : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function labelFor(row: Metrics["rows"][number]) {
  return row.page_url || row.query || (row.country ?? "") || deviceLabel[row.device ?? ""] || formatDate(row.date);
}

async function waitForJob(id: string) {
  for (let attempt = 0; attempt < 90; attempt += 1) {
    const job = await api<SyncJob>(`/api/search-console/sync-jobs/${id}`);
    if (job.status === "succeeded" || job.status === "failed") return job;
    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
  throw new Error("A sincronização continua em andamento. Atualize a página em alguns minutos.");
}
