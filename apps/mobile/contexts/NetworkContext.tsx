import { createContext, useContext, useEffect, type ReactNode } from "react";

import { registerConnectionCheck } from "@/lib/network/connectionLine";
import { useNetworkStatus } from "@/lib/network/useNetworkStatus";
import type { ConnectivityStatus } from "@/lib/network/probe";

type NetworkContextValue = {
  isOffline: boolean;
  status: ConnectivityStatus;
  /** Check the connection now (a Retry); the status follows the answer. */
  recheck: () => Promise<ConnectivityStatus>;
};

const ONLINE: NetworkContextValue = { isOffline: false, status: "online", recheck: () => Promise.resolve("online") };

const NetworkContext = createContext<NetworkContextValue | null>(null);

export function NetworkProvider({ children }: { children: ReactNode }) {
  const value = useNetworkStatus();
  // A failure said outside a hook (`sayUnlessOffline`) checks the connection with this one.
  useEffect(() => registerConnectionCheck(value.recheck), [value.recheck]);
  return <NetworkContext.Provider value={value}>{children}</NetworkContext.Provider>;
}

export function useNetwork(): NetworkContextValue {
  const ctx = useContext(NetworkContext);
  // Fall back to "online" if used outside the provider rather than crashing screens.
  return ctx ?? ONLINE;
}
