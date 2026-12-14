import { FormEvent, useEffect, useState } from "react";
import { api } from "../lib/api";
import type { Domain, Page } from "../lib/types";
import { useProject } from "../components/Layout";
import { Empty, ErrorNote, Loading } from "../components/States";

export function DomainsPage() {
  const projectId = useProject();
  const [domains, setDomains] = useState<Domain[]>([]);
  const [hostname, setHostname] = useState("");
  const [bulk, setBulk] = useState("");
  const [selected, setSelected] = useState("");
  const [pages, setPages] = useState<Page[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  async function load() {
    if (!projectId) return;
    setLoading(true);
    try {
      const items = await api<Domain[]>(`/api/projects/${projectId}/domains`);
      setDomains(items);
      setSelected((current) => current || items[0]?.id || "");
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao carregar.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    setSelected("");
    load();
  }, [projectId]);

  useEffect(() => {
    if (!selected) {
      setPages([]);
      return;
    }
    api<Page[]>(`/api/projects/domains/${selected}/pages?limit=200`).then(setPages).catch((err: Error) => setError(err.message));
  }, [selected]);

  async function addDomain(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api(`/api/projects/${projectId}/domains`, { method: "POST", body: JSON.stringify({ hostname }) });
      setHostname("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao cadastrar.");
    }
  }

  async function importUrls(event: FormEvent) {
    event.preventDefault();
    const urls = bulk.split(/\r?\n/).map((item) => item.trim()).filter(Boolean);
    try {
      const result = await api<{ created_pages: number; created_domains: number; rejected: { url: string }[] }>(
        `/api/projects/${projectId}/urls/import`,
        { method: "POST", body: JSON.stringify({ urls }) },
      );
      setMessage(`${result.created_pages} URLs novas em ${result.created_domains} domínios. ${result.rejected.length} linhas rejeitadas.`);
      setBulk("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha na importação.");
    }
  }

  if (!projectId) return <Empty title="Escolha um projeto" body="Crie um projeto na visão geral para cadastrar domínios." />;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif text-4xl">Domínios e URLs</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-[#5f574e]">
          O cadastro fica nesta central. Os sites continuam na hospedagem atual, inclusive cPanel, Hostinger ou WordPress.
        </p>
      </div>
      {error && <ErrorNote message={error} />}
      {message && <p className="text-sm text-pine">{message}</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        <form onSubmit={addDomain} className="space-y-3 rounded-3xl border border-line bg-card p-5">
          <h2 className="font-serif text-2xl">Adicionar domínio</h2>
          <input className="w-full rounded-2xl border border-line px-3 py-2" placeholder="exemplo.com" value={hostname} onChange={(e) => setHostname(e.target.value)} required />
          <button className="rounded-full bg-pine px-4 py-2 text-paper" type="submit">Cadastrar</button>
        </form>
        <form onSubmit={importUrls} className="space-y-3 rounded-3xl border border-line bg-card p-5">
          <h2 className="font-serif text-2xl">Importar URLs</h2>
          <textarea className="h-32 w-full rounded-2xl border border-line px-3 py-2" placeholder={"https://exemplo.com/\nhttps://exemplo.com/contato"} value={bulk} onChange={(e) => setBulk(e.target.value)} />
          <button className="rounded-full bg-ink px-4 py-2 text-paper" type="submit">Importar lista</button>
        </form>
      </div>
      {loading ? <Loading /> : domains.length === 0 ? <Empty title="Nenhum domínio" body="Cadastre um hostname ou cole uma lista de URLs." /> : (
        <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
          <ul className="space-y-2">
            {domains.map((domain) => (
              <li key={domain.id}>
                <button className={`w-full rounded-2xl border px-3 py-3 text-left ${selected === domain.id ? "border-pine bg-card" : "border-line"}`} onClick={() => setSelected(domain.id)}>
                  <span className="block font-medium">{domain.hostname}</span>
                  <span className="text-xs text-[#6d6458]">{domain.url_count} URLs</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="rounded-3xl border border-line bg-card p-5">
            <div className="mb-4 flex items-center justify-between">
              <h2 className="font-serif text-2xl">URLs</h2>
              <button
                className="text-sm text-clay underline"
                onClick={async () => {
                  await api(`/api/projects/domains/${selected}`, { method: "DELETE" });
                  setSelected("");
                  await load();
                }}
              >
                Remover domínio
              </button>
            </div>
            {pages.length === 0 ? <p className="text-sm text-[#6d6458]">Nenhuma URL neste domínio.</p> : (
              <ul className="divide-y divide-line text-sm">
                {pages.map((page) => (
                  <li key={page.id} className="flex items-center justify-between gap-3 py-2">
                    <span className="truncate">{page.url}</span>
                    <button className="text-clay" onClick={async () => {
                      await api(`/api/projects/pages/${page.id}`, { method: "DELETE" });
                      setPages(await api<Page[]>(`/api/projects/domains/${selected}/pages?limit=200`));
                      await load();
                    }}>remover</button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
