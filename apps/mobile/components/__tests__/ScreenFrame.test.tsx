/**
 * The screens' frame: their safe area is their own frame's, while a layer over the window
 * keeps the window's. A lost connection draws nothing over them (no banner).
 */
import { useEffect } from "react";
import { Dimensions, StyleSheet, Text } from "react-native";
import { act, render } from "@testing-library/react-native";
import { SafeAreaFrameContext, SafeAreaInsetsContext, useSafeAreaInsets } from "react-native-safe-area-context";

import * as ts from "typescript";

import { ScreenFrame } from "@/components/ScreenFrame";
import { useScreenHeight } from "@/hooks/useScreenHeight";
import { MoleculeRotateModal } from "@/components/rich/MoleculeRotateModal";
import { useWindowInsets, WindowInsetsScope } from "@/ui/hooks/useWindowInsets";

declare const __dirname: string;
const ROOT = ts.sys.resolvePath(`${__dirname}/../..`);
const WINDOW = { top: 47, bottom: 34, left: 0, right: 0 };
const seen = { screenTop: -1, windowTop: -1, layerTop: -1, mounts: 0 };
const record = (values: Partial<typeof seen>) => Object.assign(seen, values);
const mounted = () => {
  seen.mounts += 1;
};

function Screen() {
  record({ screenTop: useSafeAreaInsets().top, windowTop: useWindowInsets().top });
  useEffect(mounted, []);
  return <Text>screen</Text>;
}

function Layer() {
  record({ layerTop: useSafeAreaInsets().top });
  return null;
}

const app = () => (
  <SafeAreaInsetsContext.Provider value={WINDOW}>
    <ScreenFrame>
      <Screen />
      <WindowInsetsScope>
        <Layer />
      </WindowInsetsScope>
    </ScreenFrame>
  </SafeAreaInsetsContext.Provider>
);

beforeEach(() => {
  seen.mounts = 0;
});

it("draws no connection banner; the screens and a layer over the window read their own insets", async () => {
  const view = await render(app());
  expect(view.queryByTestId("offline-banner")).toBeNull();
  expect(view.queryByText(/reach|internet/i)).toBeNull();
  expect(seen.windowTop).toBe(WINDOW.top);
  expect(seen.layerTop).toBe(WINDOW.top);
  expect(seen.mounts).toBe(1);
});

it("keeps a full-screen page's close button clear of the notch", async () => {
  // The molecule viewer reads its insets outside its modal, under the screens' frame.
  const view = await render(
    <SafeAreaInsetsContext.Provider value={WINDOW}>
      <ScreenFrame>
        <MoleculeRotateModal visible onClose={jest.fn()} onGrant={jest.fn()} onMove={jest.fn()}>
          {() => null}
        </MoleculeRotateModal>
      </ScreenFrame>
    </SafeAreaInsetsContext.Provider>,
  );
  expect(view.getByTestId("molecule-rotate-close")).toBeTruthy();
  type Node = { props?: { style?: unknown }; children?: (Node | string)[] | null };
  const tops: unknown[] = [];
  const walk = (node: Node | string | null) => {
    if (!node || typeof node === "string") return;
    const top = (StyleSheet.flatten(node.props?.style as never) as { marginTop?: number } | undefined)?.marginTop;
    if (top !== undefined) tops.push(top);
    node.children?.forEach(walk);
  };
  walk(view.toJSON() as Node);
  // Its sheet starts below the status bar (47), not at the frame's 0 (which drew it at 8).
  expect(tops).toContain(WINDOW.top);
});

it("sizes the chat from the screens' frame, not the window", async () => {
  // What the screens' own provider measures when its frame is shorter than an 844 pt window.
  const frame = { x: 0, y: 75, width: 390, height: 769 };
  const heights: number[] = [];
  function Probe() {
    heights.push(useScreenHeight());
    return null;
  }
  await render(
    <SafeAreaFrameContext.Provider value={frame}>
      <Probe />
    </SafeAreaFrameContext.Provider>,
  );
  expect(heights.at(-1)).toBe(769);
  expect(heights.at(-1)).not.toBe(Dimensions.get("window").height);
  const chat = ts.sys.readFile(`${ROOT}/features/chat/screens/ChatScreen.tsx`) ?? "";
  expect(chat).toMatch(/windowHeight = useScreenHeight\(\)/);
  expect(chat).not.toMatch(/height: windowHeight[^}]*\} = useWindowDimensions/);
});

it("has every full-screen page's owner read the window's insets, not its screen's", () => {
  // The page covers the window, so its top bar clears the status bar whatever the screens' frame says.
  // A file that reads the screen's insets keeps them: it renders no full-screen page and hands
  // them to nothing (`insets={insets}`, or `insets,` in what a hook returns, as the graph
  // explorer's state did for its modal).
  const files = ts.sys.readDirectory(ROOT, [".ts", ".tsx"], ["node_modules", "**/__tests__"]);
  const owners = files.filter((file) => /<FullScreenModal\b/.test(ts.sys.readFile(file) ?? ""));
  expect(owners.length).toBeGreaterThan(4);
  const handsOn = /<FullScreenModal\b|insets=\{insets\}|^\s+insets,\s*$/m;
  const screenInsets = files.filter((file) => {
    const source = ts.sys.readFile(file) ?? "";
    return /useSafeAreaInsets\(/.test(source) && handsOn.test(source);
  });
  expect(screenInsets.map((file) => file.slice(ROOT.length + 1))).toEqual([]);
});
