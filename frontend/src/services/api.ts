import AsyncStorage from "@react-native-async-storage/async-storage";
import axios from "axios";

const BASE_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000";
const CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes

const http = axios.create({ baseURL: BASE_URL });

// Attach auth token to every request
http.interceptors.request.use(async (config) => {
  const token = await AsyncStorage.getItem("auth_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// ─── Feed ────────────────────────────────────────────────────────────────────

export async function fetchFeed(params: {
  limit: number;
  cursor: string | null;
}): Promise<{ articles: Article[]; next_cursor: string | null }> {
  const cacheKey = `feed:${params.cursor ?? "start"}`;
  const raw = await AsyncStorage.getItem(cacheKey);

  if (raw) {
    const { data, ts } = JSON.parse(raw) as { data: any; ts: number };
    if (Date.now() - ts < CACHE_TTL_MS) return data;
    // Stale-while-revalidate: return stale instantly, refresh in background
    _fetchFeedFromNetwork(params, cacheKey).catch(() => {});
    return data;
  }
  return _fetchFeedFromNetwork(params, cacheKey);
}

async function _fetchFeedFromNetwork(
  params: { limit: number; cursor: string | null },
  cacheKey: string
) {
  const { data } = await http.get("/feed", { params });
  await AsyncStorage.setItem(cacheKey, JSON.stringify({ data, ts: Date.now() }));
  return data;
}

// ─── Interactions ─────────────────────────────────────────────────────────────

export async function logInteraction(payload: {
  article_id: string;
  action: "like" | "dislike" | "read" | "save" | "share" | "skip";
  dwell_time: number;
  session_id: string;
}): Promise<void> {
  await http.post("/interaction", payload);
}

// ─── Preferences ──────────────────────────────────────────────────────────────

export async function updatePreferences(prefs: {
  topics: string[];
  sources: string[];
  novelty_weight: number;
  bias_slider: number;
}): Promise<void> {
  await http.put("/preferences", prefs);
  // Bust feed cache on prefs change
  const keys = await AsyncStorage.getAllKeys();
  const feedKeys = keys.filter((k) => k.startsWith("feed:"));
  await AsyncStorage.multiRemove(feedKeys);
}

// ─── Types ────────────────────────────────────────────────────────────────────

export interface Article {
  article_id: string;
  title: string;
  summary: string;
  url: string;
  source: { id: string; name: string; credibility_score: number };
  published_at: string;
  topics: string[];
  content_vector?: number[];
  trending_score: number;
  thumbnail_url?: string;
  blur_hash?: string;
}
