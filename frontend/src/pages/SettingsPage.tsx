import { useEffect, useState } from "react";
import { useAuth } from "../auth";
import { api } from "../lib/api";
import type { PublicSettings } from "../lib/types";
import { Loading } from "../components/States";

export function SettingsPage() {
  const { logout } = useAuth();
  const [settings, setSettings] = useState<PublicSettings | null>(null);

  useEffect(() => {
    api<PublicSettings>("/api/settings").then(setSettings);
  }, []);

  if (!settings) return <Loading />;

  return (
    <div className="max-w-3xl space-y-6">
      <h1 className="font-serif text-4xl">Configurações</h1>
      <p className="text-sm leading-6 text-[#5f574e]">
        Estes valores vêm do servidor. A primeira coleta cobre {settings.backfill_days} dias e as seguintes reabrem os últimos {settings.refresh_days} dias, porque o Search Console ainda altera números recentes. Datas dentro de {settings.fresh_days} dias ficam marcadas como abertas.
      </p>
      <dl className="grid gap-3 sm:grid-cols-2">
        <Item label="Pedidos por minuto" value={String(settings.requests_per_minute)} />
        <Item label="Linhas por pedido" value={String(settings.row_limit)} />
        <Item label="Teto por corte" value={String(settings.max_rows_per_group)} />
        <Item label="URLs por projeto" value={String(settings.max_urls_per_project)} />
        <Item label="OAuth configurado" value={settings.oauth_configured ? "sim" : "não"} />
        <Item label="Escopo" value={settings.scope} />
      </dl>
      <section className="space-y-3 rounded-3xl border border-line bg-card p-5 text-sm leading-6">
        <h2 className="font-serif text-2xl">Credenciais no Google Cloud</h2>
        <ol className="list-decimal space-y-2 pl-5">
          <li>Crie ou escolha um projeto em console.cloud.google.com.</li>
          <li>Ative a API Google Search Console.</li>
          <li>Na tela de consentimento OAuth, adicione o escopo {settings.scope} e o e-mail que administra as propriedades.</li>
          <li>Crie um cliente OAuth do tipo aplicativo da Web.</li>
          <li>Cadastre o URI de redirecionamento http://localhost:8000/api/integrations/google/callback.</li>
          <li>Copie o cliente e o segredo para GOOGLE_CLIENT_ID e GOOGLE_CLIENT_SECRET.</li>
        </ol>
        <p>A conta Google precisa já ser usuária da propriedade no Search Console. O detalhe completo está no README.</p>
      </section>
      <button className="text-sm underline" onClick={logout}>Sair da conta</button>
    </div>
  );
}

function Item({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-3xl border border-line bg-card px-4 py-3">
      <dt className="text-xs uppercase tracking-wide text-[#6d6458]">{label}</dt>
      <dd className="mt-1 break-all">{value}</dd>
    </div>
  );
}
