import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useEffect, useState } from "react";
import { useAuth } from "../auth";
import { api } from "../lib/api";
import type { Project } from "../lib/types";

const links = [
  ["/", "Visão geral"],
  ["/dominios", "Domínios"],
  ["/metricas", "Métricas"],
  ["/integracoes", "Integrações"],
  ["/configuracoes", "Configurações"],
];

export function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState(localStorage.getItem("seo_project") ?? "");

  useEffect(() => {
    const load = () => {
      api<Project[]>("/api/projects").then((items) => {
        setProjects(items);
        const stored = localStorage.getItem("seo_project") ?? "";
        if (!items.some((item) => item.id === stored) && items[0]) {
          setProjectId(items[0].id);
          localStorage.setItem("seo_project", items[0].id);
        }
      });
    };
    load();
    window.addEventListener("seo-projects-changed", load);
    return () => window.removeEventListener("seo-projects-changed", load);
  }, [projectId]);

  return (
    <div className="min-h-screen md:grid md:grid-cols-[240px_1fr]">
      <aside className="bg-ink text-paper flex flex-col gap-8 px-5 py-6 md:min-h-screen">
        <div>
          <p className="font-serif text-2xl leading-none">Central SEO</p>
          <p className="mt-2 text-sm text-[#d9d0c1]">Coleta real, sem números de exemplo</p>
        </div>
        <nav className="flex gap-2 overflow-auto md:flex-col">
          {links.map(([to, label]) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `rounded-full px-3 py-2 text-sm whitespace-nowrap ${isActive ? "bg-paper text-ink" : "text-[#efe8dc]"}`
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto hidden text-sm text-[#d9d0c1] md:block">
          <p className="truncate">{user?.email}</p>
          <button
            className="mt-3 underline"
            onClick={() => {
              logout();
              navigate("/entrar");
            }}
          >
            Sair
          </button>
        </div>
      </aside>
      <div>
        <header className="flex items-center justify-between gap-4 border-b border-line px-5 py-4">
          <label className="text-sm">
            Projeto
            <select
              className="ml-3 rounded-full border border-line bg-card px-3 py-2"
              value={projectId}
              onChange={(event) => {
                setProjectId(event.target.value);
                localStorage.setItem("seo_project", event.target.value);
                window.dispatchEvent(new Event("seo-project"));
              }}
            >
              {projects.length === 0 && <option value="">Nenhum projeto</option>}
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </label>
          <button className="text-sm underline md:hidden" onClick={() => { logout(); navigate("/entrar"); }}>
            Sair
          </button>
        </header>
        <main className="px-5 py-6">
          <Outlet context={{ projectId, reloadProjects: () => api<Project[]>("/api/projects").then(setProjects) }} />
        </main>
      </div>
    </div>
  );
}

export function useProject() {
  const [projectId, setProjectId] = useState(localStorage.getItem("seo_project") ?? "");
  useEffect(() => {
    const sync = () => setProjectId(localStorage.getItem("seo_project") ?? "");
    window.addEventListener("seo-project", sync);
    window.addEventListener("storage", sync);
    return () => {
      window.removeEventListener("seo-project", sync);
      window.removeEventListener("storage", sync);
    };
  }, []);
  return projectId;
}
