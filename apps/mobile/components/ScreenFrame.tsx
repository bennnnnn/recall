import type { ReactNode } from "react";
import { StyleSheet } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { WindowInsetsProvider } from "@/ui/hooks/useWindowInsets";

/**
 * The app's screens under one frame. A lost connection shows nothing here: a second's
 * drop is no news, and an action the connection stops says so where it was tried (the
 * composer's notice with Retry, `features/chat/hooks/useOfflineRetry.ts`). The screens
 * read their safe area from their own provider; a sheet, menu or full-screen page drawn
 * over the window reads the window's.
 */
export function ScreenFrame({ children }: { children: ReactNode }) {
  return (
    <WindowInsetsProvider>
      <SafeAreaProvider style={styles.frame} testID="screen-frame">
        {children}
      </SafeAreaProvider>
    </WindowInsetsProvider>
  );
}

const styles = StyleSheet.create({ frame: { flex: 1 } });
