import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import { Layout } from "./components/Layout";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { DomainsPage } from "./pages/DomainsPage";
import { MetricsPage } from "./pages/MetricsPage";
import { IntegrationsPage } from "./pages/IntegrationsPage";
import { SettingsPage } from "./pages/SettingsPage";

export function App() {
  const { user, ready } = useAuth();
  if (!ready) return <p className="p-6 text-sm">Carregando…</p>;
  return (
    <Routes>
      <Route path="/entrar" element={user ? <Navigate to="/" replace /> : <LoginPage />} />
      <Route element={user ? <Layout /> : <Navigate to="/entrar" replace />}>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/dominios" element={<DomainsPage />} />
        <Route path="/metricas" element={<MetricsPage />} />
        <Route path="/integracoes" element={<IntegrationsPage />} />
        <Route path="/configuracoes" element={<SettingsPage />} />
      </Route>
    </Routes>
  );
}
