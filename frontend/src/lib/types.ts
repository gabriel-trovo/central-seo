export type Project = { id: string; name: string; created_at: string };

export type Overview = {
  project_id: string;
  domains: number;
  urls: number;
  gsc_connected: boolean;
  oauth_configured: boolean;
  properties_linked: number;
  properties_total: number;
  last_successful_sync_at: string | null;
};

export type Domain = { id: string; hostname: string; url_count: number; created_at: string };
export type Page = { id: string; url: string; source: string; created_at: string };

export type Connection = {
  id: string;
  status: string;
  status_detail: string | null;
  scopes: string;
  created_at: string;
  property_count: number;
};

export type IntegrationStatus = {
  oauth_configured: boolean;
  gsc_connected: boolean;
  connections: Connection[];
};

export type Property = {
  id: string;
  site_url: string;
  property_type: "domain" | "url_prefix";
  permission_level: string;
  is_listed: boolean;
  linked_domains: { id: string; hostname: string; project_id: string; linked_by: string }[];
  last_job_status: string | null;
  last_successful_sync_at: string | null;
};

export type SyncJob = {
  id: string;
  property_id: string;
  trigger: string;
  status: string;
  range_start: string;
  range_end: string;
  rows_upserted: number;
  requests_made: number;
  error_message: string | null;
  warning: string | null;
  progress: { groups?: { group: string; rows: number }[]; current?: string | null } | null;
  created_at: string;
  finished_at: string | null;
};

export type MetricRow = {
  date: string | null;
  page_url: string | null;
  query: string | null;
  country: string | null;
  device: string | null;
  clicks: number;
  impressions: number;
  ctr: number;
  position: number;
  data_state: string | null;
};

export type Metrics = {
  property_id: string;
  site_url: string;
  property_type: string;
  group: string;
  dimension_group: string;
  start_date: string;
  end_date: string;
  connected: boolean;
  has_successful_sync: boolean;
  includes_fresh_data: boolean;
  position_kind: string;
  rows: MetricRow[];
  total: number;
  limit: number;
  offset: number;
  totals: { clicks: number; impressions: number; ctr: number; position: number } | null;
};

export type PublicSettings = {
  backfill_days: number;
  refresh_days: number;
  fresh_days: number;
  requests_per_minute: number;
  row_limit: number;
  max_rows_per_group: number;
  max_urls_per_project: number;
  manual_max_range_days: number;
  search_type: string;
  dimension_groups: string[];
  oauth_configured: boolean;
  scope: string;
};
