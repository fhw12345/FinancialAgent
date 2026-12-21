/**
 * Watchlist types matching backend API models.
 */

export interface WatchlistItem {
  watchlist_id: string;
  symbol: string;
  added_at: string;
  last_analyzed_at: string | null;
  notes: string | null;
  current_price: number | null;
  last_price_update: string | null;
  last_session: "pre" | "regular" | "post" | "overnight" | "closed" | null;
  day_change_percent: number | null;
  // W3.18 — extended-hours / 24h overnight companion (response-only, see portfolio.ts).
  ext_hours_price: number | null;
  ext_hours_session: "pre" | "post" | "overnight" | null;
  ext_hours_change_percent: number | null;
  ext_hours_asof: string | null;
}

export interface WatchlistItemCreate {
  symbol: string;
  notes?: string | null;
}

export interface WatchlistAnalysisResult {
  status: string;
  message?: string | null;
  symbol?: string;
  result_count?: number;
  run_id?: string | null;
  watchlist_updated?: boolean;
  last_analyzed_at?: string | null;
}
