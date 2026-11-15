"use client";

import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "./api";

/** Charge une ressource de l'API avec état de chargement, erreur et rechargement. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(Boolean(path));

  const load = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    setError(null);
    try {
      setData(await api<T>(path));
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, "Erreur inattendue"));
    } finally {
      setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    load();
  }, [load]);

  return { data, error, loading, reload: load };
}

export interface ModuleInfo {
  key: string;
  name: string;
  phase: number;
  available: boolean;
  summary: string;
}
