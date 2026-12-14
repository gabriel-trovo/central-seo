import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth";
import { ErrorNote } from "../components/States";

export function LoginPage() {
  const { login, register } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      if (mode === "login") await login(email, password);
      else await register(email, password);
      navigate("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao entrar.");
    }
  }

  return (
    <div className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6">
      <p className="font-serif text-4xl">Central SEO</p>
      <p className="mt-3 text-sm leading-6 text-[#5f574e]">
        Uma instalação central para acompanhar domínios hospedados em qualquer servidor. Os gráficos só aparecem depois
        de uma sincronização real do Search Console.
      </p>
      <form onSubmit={submit} className="mt-8 space-y-4 rounded-3xl border border-line bg-card p-5">
        <h1 className="text-lg">{mode === "login" ? "Entrar" : "Criar conta"}</h1>
        {error && <ErrorNote message={error} />}
        <label className="block text-sm">
          E-mail
          <input className="mt-1 w-full rounded-2xl border border-line px-3 py-2" value={email} onChange={(e) => setEmail(e.target.value)} type="email" required />
        </label>
        <label className="block text-sm">
          Senha
          <input className="mt-1 w-full rounded-2xl border border-line px-3 py-2" value={password} onChange={(e) => setPassword(e.target.value)} type="password" minLength={8} required />
        </label>
        <button className="w-full rounded-full bg-pine px-4 py-2 text-paper" type="submit">
          {mode === "login" ? "Entrar" : "Criar conta"}
        </button>
        <button
          type="button"
          className="text-sm underline"
          onClick={() => setMode(mode === "login" ? "register" : "login")}
        >
          {mode === "login" ? "Ainda não tenho conta" : "Já tenho conta"}
        </button>
      </form>
    </div>
  );
}
