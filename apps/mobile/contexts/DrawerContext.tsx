import { createContext, useContext, type ReactNode } from "react";

/**
 * Whether the drawer is open, for the pieces that draw differently while it is (the composer,
 * the header, the drawer's list). The chat screen under it does not read it, so it never
 * re-renders when the drawer opens or closes; opening and closing it is `features/chat/drawer/drawer.ts`.
 */
const DrawerOpenContext = createContext(false);

export function DrawerProvider({ isOpen, children }: { isOpen: boolean; children: ReactNode }) {
  return <DrawerOpenContext.Provider value={isOpen}>{children}</DrawerOpenContext.Provider>;
}

/** True while the drawer is open; the caller renders again when it opens or closes. False outside a drawer. */
export function useDrawerOpen(): boolean {
  return useContext(DrawerOpenContext);
}

/** Renders `children` only while the drawer is closed; nothing above it renders when that changes. */
export function WhileDrawerClosed({ children }: { children: ReactNode }) {
  return useDrawerOpen() ? null : children;
}
