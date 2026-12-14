export function formatNumber(value: number) {
  return new Intl.NumberFormat("pt-BR").format(value);
}

export function formatCtr(value: number) {
  return new Intl.NumberFormat("pt-BR", { style: "percent", maximumFractionDigits: 1 }).format(value);
}

export function formatPosition(value: number) {
  return new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value);
}

export function formatDate(value: string | null) {
  if (!value) return "—";
  const [date] = value.split("T");
  const [year, month, day] = date.split("-");
  if (!year || !month || !day) return value;
  return `${day}/${month}/${year}`;
}

export function formatWhen(value: string | null) {
  if (!value) return "nenhuma";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return formatDate(value);
  return new Intl.DateTimeFormat("pt-BR", { dateStyle: "short", timeStyle: "short" }).format(date);
}

export const propertyTypeLabel: Record<string, string> = {
  domain: "Domínio",
  url_prefix: "Prefixo de URL",
};

export const deviceLabel: Record<string, string> = {
  DESKTOP: "Desktop",
  MOBILE: "Celular",
  TABLET: "Tablet",
};
