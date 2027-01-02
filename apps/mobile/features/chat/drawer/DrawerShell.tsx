/**
 * Custom slide drawer. Chat stays mounted; the sidebar slides in from the
 * left. Open via the header button, Android back, or an interactive swipe
 * from the left edge; close via scrim tap, back, or by dragging the panel.
 *
 * Edge open uses Gesture.Pan with manualActivation (same claim rules as the
 * old PanResponder) so taps on the header menu button are not stolen by an
 * opaque left-edge hit strip. When the drawer is open, a horizontal drag on
 * the panel itself moves it (vertical list scroll still wins).
 */
/* eslint-disable react-hooks/immutability -- Reanimated shared values are mutated on the UI thread by design */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import {
  AccessibilityInfo,
  findNodeHandle,
  Keyboard,
  Pressable,
  StyleSheet,
  useWindowDimensions,
  View,
  type HostInstance,
} from "react-native";
import { useTranslation } from "react-i18next";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Animated, {
  runOnJS,
  useAnimatedStyle,
  useSharedValue,
  withSpring,
  withTiming,
} from "react-native-reanimated";

import { drawerBackground } from "@/features/chat/drawer/conversationListStyles";
import { ConversationList } from "@/features/chat/drawer/ConversationList";
import { DrawerProvider } from "@/contexts/DrawerContext";
import { registerDrawer } from "@/features/chat/drawer/drawer";
import { drawerHeld, onTouchHeld } from "@/features/chat/drawer/heldTouch";
import { cappedDrawerWidth } from "@/features/chat/drawer/drawerPan";
import { tap } from "@/lib/haptics";
import { useReduceMotion } from "@/lib/theme/reduceMotion";
import { shadowOverlay } from "@/lib/theme/shadow";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { useLatestRef } from "@/lib/latestRef";
import { useAndroidBack } from "@/ui/overlay/useAndroidBack";

/** Left-edge hit slop for swipe-to-open (pt). Must stay a local const — Reanimated worklets cannot read imported names here. */
const EDGE_WIDTH = 28;
/** Horizontal travel on the open panel before a touch becomes a drawer drag, not a press. */
const PANEL_DRAG = 24;
/** Fraction of drawer width that counts as "open enough" to finish open. */
const OPEN_PROGRESS = 0.35;
/** Horizontal velocity (px/s from RNGH) to fling open/closed. */
const FLING_VX = 800;

const SPRING = {
  damping: 28,
  stiffness: 280,
  // Without this the panel overshoots past 0, a strip of chat shows on the
  // left, then the drawer springs back — looks like the screen flashing through.
  overshootClamping: true,
} as const;

/**
 * What keeps an edge swipe from opening the drawer. `touchHeld`: 1 while the touch now down
 * holds a key, whose slide is the key's until the next touch. `shut`: 1 during a live talk call.
 */
function useDrawerHeld() {
  const touchHeld = useSharedValue(0);
  const shut = useSharedValue(drawerHeld.get() ? 1 : 0);
  useEffect(() => onTouchHeld(() => { touchHeld.value = 1; }), [touchHeld]);
  useEffect(() => drawerHeld.subscribe(() => { shut.value = drawerHeld.get() ? 1 : 0; }), [shut]);
  return { touchHeld, shut };
}

/** A screen reader moves into the panel when it opens, as it does into a Sheet. */
function usePanelFocus(open: boolean, panelRef: RefObject<HostInstance | null>) {
  useEffect(() => {
    if (!open) return;
    const frame = requestAnimationFrame(() => {
      const tag = findNodeHandle(panelRef.current);
      if (tag != null) AccessibilityInfo.setAccessibilityFocus(tag);
    });
    return () => cancelAnimationFrame(frame);
  }, [open, panelRef]);
}

/** Keeps the drawer shut while `held` (a live talk call is up). */
export function useDrawerHeldBy(held: boolean): void {
  useEffect(() => {
    drawerHeld.set(held);
    return () => drawerHeld.set(false);
  }, [held]);
}

export function DrawerShell({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const { width } = useWindowDimensions();
  const theme = useTheme();
  const reduceMotion = useReduceMotion();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const drawerWidth = cappedDrawerWidth(width);

  const translateX = useSharedValue(-drawerWidth);
  const overlayOpacity = useSharedValue(0);
  const dragStartX = useSharedValue(-drawerWidth);
  const widthSV = useSharedValue(drawerWidth);
  const isOpenSV = useSharedValue(0);
  const touchStartX = useSharedValue(0);
  const touchStartY = useSharedValue(0);
  const { touchHeld, shut } = useDrawerHeld();
  const didActivate = useSharedValue(0);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const drawerOpenRef = useLatestRef(drawerOpen);
  const panelRef = useRef<HostInstance>(null);

  useEffect(() => {
    widthSV.value = drawerWidth;
    if (!drawerOpenRef.current) {
      translateX.value = -drawerWidth;
    }
  }, [drawerWidth, translateX, widthSV, drawerOpenRef]);

  const syncDrawer = useCallback((open: boolean, withHaptic: boolean) => {
    drawerOpenRef.current = open;
    setDrawerOpen(open);
    if (open && withHaptic) tap();
    if (open) Keyboard.dismiss();
  }, [drawerOpenRef]);

  // Gesture callbacks run this on the UI thread before notifying React. Buttons
  // use the same targets from JS, including the reduced-motion path.
  const animateTo = useCallback((open: boolean) => {
    "worklet";
    isOpenSV.value = open ? 1 : 0;
    const x = open ? 0 : -widthSV.value;
    translateX.value = reduceMotion ? x : withSpring(x, SPRING);
    overlayOpacity.value = open ? 1 : reduceMotion ? 0 : withTiming(0, { duration: 150 });
  }, [isOpenSV, widthSV, translateX, overlayOpacity, reduceMotion]);

  const settleToRef = useLatestRef((open: boolean, withHaptic: boolean) => {
    animateTo(open);
    syncDrawer(open, withHaptic);
  });

  const open = useCallback(() => settleToRef.current(true, true), [settleToRef]);
  const close = useCallback(() => settleToRef.current(false, false), [settleToRef]);

  useEffect(() => registerDrawer(open, close, () => drawerOpenRef.current), [open, close, drawerOpenRef]);

  // Listening from the moment it opens, so Back closes the drawer before the math pad or
  // the full-height editor it covers.
  useAndroidBack(drawerOpen, close);

  usePanelFocus(drawerOpen, panelRef);

  // The builder runs in render, but its callbacks run on touch events; React's compiler
  // cannot tell them apart, so it reads their ref use as a render read.
  /* eslint-disable react-hooks/refs -- the gesture callbacks read refs on touch, not in render */
  const pan = useMemo(
    () =>
      Gesture.Pan()
        .manualActivation(true)
        .onBegin((e) => {
          // Window coords — view-local `e.x` is 0 for composer/mic taps and
          // looks like an edge swipe, which opens the drawer and then leaves
          // the panel on screen with React still "closed" (taps fall through).
          touchStartX.value = e.absoluteX;
          touchStartY.value = e.absoluteY;
          touchHeld.value = 0;
          didActivate.value = 0;
        })
        .onTouchesMove((e, manager) => {
          // Claimed once, stays claimed: failing an active drag cancels it on Android (S23 edge swipe).
          if (didActivate.value !== 0) return;
          const t = e.changedTouches[0];
          if (!t) return;
          const dx = t.absoluteX - touchStartX.value;
          const dy = t.absoluteY - touchStartY.value;
          // Wait for a clear move before claiming (lets header taps through).
          if (Math.abs(dx) < 10 && Math.abs(dy) < 10) return;
          if (Math.abs(dy) >= Math.abs(dx)) {
            manager.fail();
            return;
          }
          const w = widthSV.value;
          const openNow = isOpenSV.value > 0.5;
          // Inline, not an imported helper: worklets cannot close over
          // imported helpers without a Hermes "Property doesn't exist" crash.
          // A short slide on a row is a press, not a drawer drag.
          const onPanel = openNow && touchStartX.value < w && dx < 0;
          if (onPanel && -dx < PANEL_DRAG) return;
          const onScrimClose = openNow && touchStartX.value >= w && dx < 0;
          const onEdgeOpen = !openNow && touchHeld.value === 0 && shut.value === 0 && touchStartX.value <= EDGE_WIDTH && dx > 0;
          if (onPanel || onScrimClose || onEdgeOpen) {
            didActivate.value = 1;
            manager.activate();
          } else {
            manager.fail();
          }
        })
        // A tap never moves enough to activate. Fail on release so the button
        // underneath gets the press — otherwise the undecided pan swallows it
        // and New chat, Settings and the nav rows do nothing.
        .onTouchesUp((_e, manager) => { if (didActivate.value === 0) manager.fail(); })
        .onTouchesCancelled((_e, manager) => { if (didActivate.value === 0) manager.fail(); })
        .onStart(() => {
          didActivate.value = 1;
          dragStartX.value = translateX.value;
          if (isOpenSV.value < 0.5) {
            isOpenSV.value = 1;
            runOnJS(syncDrawer)(true, false);
          }
        })
        .onUpdate((e) => {
          const w = widthSV.value;
          const next = Math.max(-w, Math.min(0, dragStartX.value + e.translationX));
          translateX.value = next;
          overlayOpacity.value = 1 + next / w;
        })
        .onEnd((e, success) => {
          if (!success) return;
          const w = widthSV.value;
          const next = Math.max(-w, Math.min(0, dragStartX.value + e.translationX));
          const progress = 1 + next / w;
          const flingOpen = e.velocityX > FLING_VX;
          const flingClose = e.velocityX < -FLING_VX;
          const shouldOpen = flingOpen || (!flingClose && progress >= OPEN_PROGRESS);
          animateTo(shouldOpen);
          runOnJS(syncDrawer)(shouldOpen, shouldOpen && progress < 1);
        })
        .onFinalize((_e, success) => {
          // Only settle cancelled *active* drags — never after a failed claim,
          // or a header menu tap would race settle(false) against open().
          if (!success && didActivate.value) {
            const progress = 1 + translateX.value / widthSV.value;
            animateTo(progress >= OPEN_PROGRESS);
            runOnJS(syncDrawer)(progress >= OPEN_PROGRESS, false);
          }
          didActivate.value = 0;
        }),
    [
      didActivate,
      dragStartX,
      isOpenSV,
      animateTo,
      overlayOpacity,
      syncDrawer,
      touchHeld, shut,
      touchStartX,
      touchStartY,
      translateX,
      widthSV,
    ],
  );
  /* eslint-enable react-hooks/refs */

  const drawerStyle = useAnimatedStyle(() => ({
    transform: [{ translateX: translateX.value }],
  }));

  const overlayStyle = useAnimatedStyle(() => ({
    opacity: overlayOpacity.value,
  }));

  return (
    <DrawerProvider isOpen={drawerOpen}>
      <GestureDetector gesture={pan}>
        <View style={s.root}>
          <View style={s.rootInner}>
            {/* A screen reader reaches one side at a time: the chat, or the open panel. */}
            <View
              style={[
                s.content,
                drawerOpen && s.contentBehind,
                { pointerEvents: drawerOpen ? "none" : "auto" },
              ]}
              accessibilityElementsHidden={drawerOpen}
              importantForAccessibility={drawerOpen ? "no-hide-descendants" : "auto"}
            >
              {children}
            </View>

            <Animated.View
              style={[
                s.overlay,
                { backgroundColor: theme.scrim },
                overlayStyle,
                { pointerEvents: "none" },
              ]}
            />

            <Animated.View
              style={[
                s.tapClose,
                overlayStyle,
                { pointerEvents: drawerOpen ? "auto" : "none" },
              ]}
            >
              <Pressable
                style={StyleSheet.absoluteFill}
                onPress={close}
                accessible={drawerOpen}
                accessibilityRole="button"
                accessibilityLabel={t("common.close")}
              />
            </Animated.View>

            <Animated.View
              ref={panelRef}
              accessibilityViewIsModal={drawerOpen}
              accessibilityElementsHidden={!drawerOpen}
              importantForAccessibility={drawerOpen ? "auto" : "no-hide-descendants"}
              onAccessibilityEscape={close}
              style={[
                s.drawer,
                {
                  width: drawerWidth,
                  // Always receive hits while on-screen. Gating on React
                  // `drawerOpen` left a visible panel with pointerEvents none
                  // after a bad edge claim — New chat then focused the composer.
                  pointerEvents: "auto",
                },
                drawerStyle,
              ]}
            >
              <ConversationList />
            </Animated.View>
          </View>
        </View>
      </GestureDetector>
    </DrawerProvider>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    root: { flex: 1 },
    rootInner: { flex: 1 },
    content: { flex: 1, zIndex: 1 },
    contentBehind: { zIndex: 0 },
    overlay: {
      ...StyleSheet.absoluteFill,
      zIndex: 150,
    },
    tapClose: {
      ...StyleSheet.absoluteFill,
      zIndex: 160,
    },
    drawer: {
      backgroundColor: drawerBackground(theme),
      position: "absolute",
      top: 0,
      bottom: 0,
      left: 0,
      ...shadowOverlay(theme),
      // Side panel casts onto chat to the right, not down like a floating menu.
      shadowOffset: { width: 4, height: 0 },
      zIndex: 200,
      overflow: "hidden",
    },
  });
}
