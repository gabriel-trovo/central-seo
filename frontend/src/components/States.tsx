export function Loading() {
  return <p className="text-sm text-[#6d6458]">Carregando…</p>;
}

export function ErrorNote({ message }: { message: string }) {
  return <p className="rounded-2xl border border-[#f0c7b6] bg-[#fff4ee] px-4 py-3 text-sm text-clay">{message}</p>;
}

export function Empty({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-3xl border border-dashed border-line bg-card px-5 py-8">
      <h2 className="font-serif text-2xl">{title}</h2>
      <p className="mt-2 max-w-xl text-sm leading-6 text-[#5f574e]">{body}</p>
    </div>
  );
}
