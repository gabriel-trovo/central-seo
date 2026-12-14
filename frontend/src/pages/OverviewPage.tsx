import { FormEvent, useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { formatCtr, formatDate, formatNumber, formatPosition, formatWhen, propertyTypeLabel } from "../lib/format";
import type { Metrics, Overview, Project, Property } from "../lib/types";
import { useProject } from "../components/Layout";
import { Empty, ErrorNote, Loading } from "../components/States";

export function OverviewPage() {
  const projectId = useProject();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [properties, setProperties] = useState<Property[]>([]);
  const [propertyId, setPropertyId] = useState("");
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!projectId) {
      setLoading(false);
      setOverview(null);
      return;
    }
    setLoading(true);
    Promise.all([
      api<Overview>(`/api/projects/${projectId}/overview`),
      api<Property[]>("/api/search-console/properties"),
    ])
      .then(([nextOverview, nextProperties]) => {
        setOverview(nextOverview);
        setProperties(nextProperties);
        setPropertyId((current) => current || nextProperties[0]?.id || "");
        setError("");
      })
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, [projectId]);

  useEffect(() => {
    if (!propertyId) {
      setMetrics(null);
      return;
    }
    api<Metrics>(`/api/search-console/properties/${propertyId}/metrics?group=date`)
      .then(setMetrics)
      .catch((err: Error) => setError(err.message));
  }, [propertyId]);

  async function createProject(event: FormEvent) {
    event.preventDefault();
    const project = await api<Project>("/api/projects", { method: "POST", body: JSON.stringify({ name }) });
    localStorage.setItem("seo_project", project.id);
    window.dispatchEvent(new Event("seo-projects-changed"));
    window.dispatchEvent(new Event("seo-project"));
    setName("");
  }

  if (!projectId) {
    return (
      <form onSubmit={createProject} className="max-w-lg space-y-4">
        <h1 className="font-serif text-4xl">Crie o primeiro projeto</h1>
        <p className="text-sm leading-6 text-[#5f574e]">Um projeto agrupa os domínios que você quer acompanhar.</p>
        <input className="w-full rounded-2xl border border-line bg-card px-3 py-2" placeholder="Nome do projeto" value={name} onChange={(e) => setName(e.target.value)} required />
        <button className="rounded-full bg-pine px-4 py-2 text-paper" type="submit">Criar projeto</button>
      </form>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-4xl">Visão geral</h1>
        <p className="mt-2 text-sm text-[#5f574e]">Cadastro local e, quando houver conexão, dados importados do Search Console.</p>
      </div>
      {error && <ErrorNote message={error} />}
      {loading || !overview ? (
        <Loading />
      ) : (
        <>
          <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Card label="Domínios cadastrados" value={formatNumber(overview.domains)} />
            <Card label="URLs cadastradas" value={formatNumber(overview.urls)} />
            <Card label="Propriedades conectadas" value={overview.gsc_connected ? formatNumber(overview.properties_total) : "—"} />
            <Card label="Última sincronização" value={formatWhen(overview.last_successful_sync_at)} />
          </section>

          {!overview.gsc_connected && (
            <Empty
              title="Search Console desconectado"
              body="Conecte uma conta em Integrações para importar cliques, impressões, CTR e posição média. Nenhum desempenho é exibido antes de existir uma sincronização concluída."
            />
          )}

          {overview.gsc_connected && properties.length === 0 && (
            <Empty title="Nenhuma propriedade importada" body="A conta está conectada, mas o Google ainda não devolveu propriedades. Importe novamente na tela de integrações." />
          )}

          {properties.length > 0 && (
            <section className="space-y-4 rounded-3xl border border-line bg-card p-5">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <h2 className="font-serif text-2xl">Cliques e impressões</h2>
                  <p className="text-sm text-[#5f574e]">Posição média do Search Console. Não é a posição exata de uma busca.</p>
                </div>
                <select className="rounded-full border border-line px-3 py-2 text-sm" value={propertyId} onChange={(e) => setPropertyId(e.target.value)}>
                  {properties.map((property) => (
                    <option key={property.id} value={property.id}>
                      {propertyTypeLabel[property.property_type]} · {property.site_url}
                    </option>
                  ))}
                </select>
              </div>
              {metrics && !metrics.has_successful_sync && (
                <Empty title="Sem dados sincronizados" body="A propriedade existe, mas nenhuma coleta foi concluída. Inicie uma sincronização na tela de métricas." />
              )}
              {metrics?.has_successful_sync && metrics.rows.length === 0 && (
                <Empty title="O período não tem linhas" body="O Search Console omite combinações sem impressões. Ajuste o intervalo ou sincronize de novo." />
              )}
              {metrics?.totals && metrics.rows.length > 0 && (
                <>
                  <div className="grid gap-3 sm:grid-cols-4">
                    <Card label="Cliques no período" value={formatNumber(metrics.totals.clicks)} />
                    <Card label="Impressões" value={formatNumber(metrics.totals.impressions)} />
                    <Card label="CTR" value={formatCtr(metrics.totals.ctr)} />
                    <Card label="Posição média" value={formatPosition(metrics.totals.position)} />
                  </div>
                  <p className="text-xs text-[#6d6458]">
                    {formatDate(metrics.start_date)} a {formatDate(metrics.end_date)} · {metrics.site_url}
                    {metrics.includes_fresh_data ? " · parte do período ainda pode mudar" : ""}
                  </p>
                  <div className="h-64">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={metrics.rows.map((row) => ({ data: formatDate(row.date), cliques: row.clicks, impressoes: row.impressions }))}>
                        <CartesianGrid stroke="#e4dccb" />
                        <XAxis dataKey="data" tick={{ fontSize: 12 }} />
                        <YAxis tick={{ fontSize: 12 }} />
                        <Tooltip />
                        <Line type="monotone" dataKey="cliques" name="Cliques" stroke="#0f6e56" strokeWidth={2} dot={false} />
                        <Line type="monotone" dataKey="impressoes" name="Impressões" stroke="#9a3412" strokeWidth={2} dot={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                </>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}

function Card({ label, value }: { label: string; value: string }) {
  return (
    <article className="rounded-3xl border border-line bg-card px-4 py-4">
      <p className="text-xs uppercase tracking-wide text-[#6d6458]">{label}</p>
      <p className="mt-2 font-serif text-3xl">{value}</p>
    </article>
  );
}
