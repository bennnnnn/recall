import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { useAuthOptional } from "@/contexts/AuthContext";
import { useAccountSession } from "@/contexts/accountSession";
import { api, type ModelInfo } from "@/lib/api";
import { getSessionGeneration } from "@/lib/auth/session";
import { readCachedModels, writeCachedModels } from "@/lib/models/cache";
import { MODEL_CATALOG_FALLBACK } from "@/lib/models/catalogFallback";
import { shouldRefreshModels } from "@/lib/models/refresh";
import { FOREGROUND_STALE_MS } from "@/lib/cache/freshness";
import { hasPlanFeature } from "@/lib/plan";

const AUTO_MODEL_ID = "auto";

const MODEL_REFRESH_TTL_MS = FOREGROUND_STALE_MS.models;

function defaultModelPreferences(
  models: ModelInfo[],
  isPaid: boolean,
): string[] {
  const ids = models
    .filter((m) => m.available && (isPaid || m.plan_access === "free"))
    .map((m) => m.id);
  return [AUTO_MODEL_ID, ...ids];
}

export function buildModelPreferences(
  auto: boolean,
  modelIds: Iterable<string>,
): string[] {
  const ids = [...modelIds];
  return auto ? [AUTO_MODEL_ID, ...ids] : ids;
}

type ModelsContextValue = {
  models: ModelInfo[];
  loading: boolean;
  refresh: () => Promise<void>;
  /** Read /models again when this account's copy is older than the window: the Models
   * screen calls it on focus, the one place the live catalog is shown. */
  refreshIfStale: () => void;
  isPaid: boolean;
  autoEnabled: boolean;
  modelEnabledSet: Set<string>;
  enabledSet: Set<string>;
  preferences: string[];
  AUTO_MODEL_ID: string;
};

const ModelsContext = createContext<ModelsContextValue | null>(null);

/** A catalog belongs to the account that fetched it, so after signout or an
 * account switch the list falls back at once instead of showing the last one. */
type AccountCatalog = { userId: string; models: ModelInfo[] };

export function ModelsProvider({ children }: { children: ReactNode }) {
  const auth = useAuthOptional();
  // Keyed on the account: the hourly token rotation re-read /models (code-health audit NET-11).
  const { account, getToken } = useAccountSession();
  const user = auth?.user;
  const userId = user?.id;
  const [catalog, setCatalog] = useState<AccountCatalog | null>(null);
  const models =
    catalog && catalog.userId === userId ? catalog.models : MODEL_CATALOG_FALLBACK;
  const [loading, setLoading] = useState(false);
  const inflightRef = useRef<{ userId: string; task: Promise<void> } | null>(null);
  // When this account's catalog was last read (an account switch reads its own).
  const lastFetchedRef = useRef<{ userId: string; at: number } | null>(null);

  // Paint the last catalog this account fetched, unless /models already answered.
  useEffect(() => {
    if (!userId) return;
    let cancelled = false;
    void readCachedModels(userId).then((cached) => {
      if (cancelled || !cached) return;
      setCatalog((current) =>
        current?.userId === userId ? current : { userId, models: cached },
      );
    });
    return () => {
      cancelled = true;
    };
  }, [userId]);

  const refresh = useCallback(async () => {
    const token = getToken();
    if (!account || !token || !userId) return;
    // Another account's read still out is not this one's: its answer is dropped at the session check.
    if (inflightRef.current?.userId === userId) return inflightRef.current.task;
    setLoading(true);
    const session = getSessionGeneration();
    const task = (async () => {
      try {
        const fetched = await api.listModels(token);
        // A list that lands after signout is neither shown nor kept.
        if (session !== getSessionGeneration()) return;
        if (fetched.length > 0) { // an empty answer is no catalog: the next focus asks again
          setCatalog({ userId, models: fetched });
          void writeCachedModels(userId, fetched);
          lastFetchedRef.current = { userId, at: Date.now() };
        }
      } catch {
        /* keep the cached or fallback list */
      } finally {
        setLoading(false);
      }
    })();
    const entry = { userId, task };
    inflightRef.current = entry;
    try {
      await task;
    } finally {
      if (inflightRef.current === entry) inflightRef.current = null;
    }
  }, [account, getToken, userId]);

  // No read at launch or on a return: the chat sends Auto or the user's own saved models, and
  // the disk copy (or the fallback) paints the rest. Only the Models screen shows the live
  // catalog, so it asks on focus.
  const refreshIfStale = useCallback(() => {
    const last = lastFetchedRef.current;
    const at = last && last.userId === userId ? last.at : 0;
    if (shouldRefreshModels(at, Date.now(), MODEL_REFRESH_TTL_MS)) void refresh();
  }, [refresh, userId]);

  // Paid plans (Plus and Pro) unlock every model; the server enforces it.
  const isPaid = hasPlanFeature(user, "all_models");

  const preferences = useMemo(
    () => user?.enabled_models ?? defaultModelPreferences(models, isPaid),
    [user?.enabled_models, models, isPaid],
  );

  const autoEnabled = preferences.includes(AUTO_MODEL_ID);

  // "Auto" saved alone (no models listed) uses the plan's default models, so
  // those are the ones switched on: every switch showed off while Auto used them.
  const modelEnabledSet = useMemo(() => {
    const chosen = preferences.filter((id) => id !== AUTO_MODEL_ID);
    const ids = chosen.length
      ? chosen
      : defaultModelPreferences(models, isPaid).filter((id) => id !== AUTO_MODEL_ID);
    return new Set(ids);
  }, [preferences, models, isPaid]);

  const value = useMemo(
    () => ({
      models,
      loading,
      refresh,
      refreshIfStale,
      isPaid,
      autoEnabled,
      modelEnabledSet,
      enabledSet: modelEnabledSet,
      preferences,
      AUTO_MODEL_ID,
    }),
    [
      models,
      loading,
      refresh,
      refreshIfStale,
      isPaid,
      autoEnabled,
      modelEnabledSet,
      preferences,
    ],
  );

  return (
    <ModelsContext.Provider value={value}>{children}</ModelsContext.Provider>
  );
}

export function useModelsContext() {
  const ctx = useContext(ModelsContext);
  if (!ctx) {
    throw new Error("useModelsContext must be used within ModelsProvider");
  }
  return ctx;
}
