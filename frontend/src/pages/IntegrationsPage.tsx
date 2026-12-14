import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { formatWhen, propertyTypeLabel } from "../lib/format";
import type { IntegrationStatus, Property } from "../lib/types";
import { Empty, ErrorNote, Loading } from "../components/States";

export function IntegrationsPage() {
  const [params] = useSearchParams();
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [properties, setProperties] = useState<Property[]>([]);
  const [error, setError] = useState(params.get("erro") ?? "");
  const [notice, setNotice] = useState(params.get("conectado") ? "Conta conectada. As propriedades autorizadas foram importadas." : "");
  const [loading, setLoading] = useState(true);

  async function load() {
    const [nextStatus, nextProperties] = await Promise.all([
      api<IntegrationStatus>("/api/integrations/google/status"),
      api<Property[]>("/api/search-console/properties"),
    ]);
    setStatus(nextStatus);
    setProperties(nextProperties);
  }

  useEffect(() => {
    load().catch((err: Error) => setError(err.message)).finally(() => setLoading(false));
  }, []);

  async function connect() {
    const result = await api<{ authorization_url: string }>("/api/integrations/google/authorize");
    window.location.href = result.authorization_url;
  }

  if (loading || !status) return <Loading />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-4xl">Integrações</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-[#5f574e]">
          A conexão usa apenas o escopo de leitura do Search Console. Os tokens ficam criptografados e não aparecem nesta tela.
        </p>
      </div>
      {error && <ErrorNote message={error} />}
      {notice && <p className="text-sm text-pine">{notice}</p>}
      {!status.oauth_configured && (
        <Empty
          title="Credenciais OAuth ausentes"
          body="Defina GOOGLE_CLIENT_ID e GOOGLE_CLIENT_SECRET no ambiente da API. O passo a passo está em Configurações e no README."
        />
      )}
      <button className="rounded-full bg-pine px-4 py-2 text-paper disabled:opacity-40" disabled={!status.oauth_configured} onClick={connect}>
        Conectar Google Search Console
      </button>
      {status.connections.length === 0 ? <Empty title="Nenhuma conta conectada" body="Depois da autorização, as propriedades de domínio e de prefixo de URL aparecem com o identificador exato devolvido pelo Google." /> : (
        <ul className="space-y-3">
          {status.connections.map((connection) => (
            <li key={connection.id} className="rounded-3xl border border-line bg-card p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="font-medium">Conta Google · {connection.status === "active" ? "ativa" : connection.status}</p>
                  <p className="text-sm text-[#6d6458]">{connection.property_count} propriedades · desde {formatWhen(connection.created_at)}</p>
                  <p className="mt-1 text-xs text-[#6d6458]">Escopo: {connection.scopes}</p>
                  {connection.status_detail && <p className="mt-2 text-sm text-clay">{connection.status_detail}</p>}
                </div>
                <div className="flex gap-3 text-sm">
                  <button className="underline" onClick={async () => {
                    try {
                      await api(`/api/integrations/google/connections/${connection.id}/import`, { method: "POST" });
                      setNotice("Propriedades atualizadas.");
                      await load();
                    } catch (err) {
                      setError(err instanceof Error ? err.message : "Falha ao importar.");
                    }
                  }}>Importar de novo</button>
                  <button className="text-clay underline" onClick={async () => {
                    await api(`/api/integrations/google/connections/${connection.id}`, { method: "DELETE" });
                    await load();
                  }}>Desconectar</button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {properties.length > 0 && (
        <div className="overflow-auto rounded-3xl border border-line bg-card">
          <table className="w-full text-left text-sm">
            <thead className="text-[#6d6458]">
              <tr>
                <th className="px-4 py-3">Tipo</th>
                <th className="px-4 py-3">Identificador</th>
                <th className="px-4 py-3">Domínios</th>
                <th className="px-4 py-3">Última coleta</th>
              </tr>
            </thead>
            <tbody>
              {properties.map((property) => (
                <tr key={property.id} className="border-t border-line">
                  <td className="px-4 py-3">{propertyTypeLabel[property.property_type]}</td>
                  <td className="px-4 py-3 font-mono text-xs">{property.site_url}</td>
                  <td className="px-4 py-3">{property.linked_domains.map((domain) => domain.hostname).join(", ") || "sem associação"}</td>
                  <td className="px-4 py-3">{formatWhen(property.last_successful_sync_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
