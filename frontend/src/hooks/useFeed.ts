import { useState, useCallback, useRef, useEffect } from "react";
import { fetchFeed, Article } from "../services/api";

export function useFeed() {
  const [articles, setArticles] = useState<Article[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [hasMore, setHasMore] = useState(true);
  const cursor = useRef<string | null>(null);
  const fetching = useRef(false);

  const load = useCallback(async (reset = false) => {
    if (fetching.current) return;
    fetching.current = true;
    if (reset) {
      cursor.current = null;
      setArticles([]);
    }
    try {
      const data = await fetchFeed({ limit: 20, cursor: cursor.current });
      cursor.current = data.next_cursor;
      setArticles((prev) => (reset ? data.articles : [...prev, ...data.articles]));
      setHasMore(!!data.next_cursor);
    } catch (err) {
      console.error("Feed load error:", err);
    } finally {
      setLoading(false);
      setRefreshing(false);
      fetching.current = false;
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const fetchMore = useCallback(() => {
    if (hasMore && !fetching.current) load();
  }, [hasMore, load]);

  const refresh = useCallback(() => {
    setRefreshing(true);
    load(true);
  }, [load]);

  return { articles, loading, refreshing, hasMore, fetchMore, refresh };
}
