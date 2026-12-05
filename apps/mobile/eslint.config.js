// https://docs.expo.dev/guides/using-eslint/
const { defineConfig } = require('eslint/config');
const expoConfig = require("eslint-config-expo/flat");

/**
 * Imports the UI kit replaces. Screens use the kit's component instead, so a
 * feature cannot quietly bring back its own version.
 */
const REPLACED_BY_UI_KIT = [
  {
    name: "@expo/vector-icons",
    message: "Use Icon from @/ui/icons/Icon (Lucide line icons), or BrandMark for logos.",
  },
  {
    name: "@react-native-community/datetimepicker",
    message: "Use TimePickerDialog / DatePickerDialog from @/ui/pickers.",
  },
];

/** Popups live in ui/overlay; everything else asks it for one. Tests may still spy on Alert. */
const POPUPS_OWNED_BY_UI_KIT = [
  {
    name: "react-native",
    importNames: ["Alert"],
    message: "Use confirmDialog / alertDialog from @/ui/overlay/dialogs, or a toast for a passing error.",
  },
  {
    name: "react-native",
    importNames: ["Modal"],
    message: "Use Sheet, Overlay or FullScreenModal from @/ui/overlay.",
  },
];

/**
 * Android Back goes through useAndroidBack (ui/overlay), which adds one listener when a thing
 * opens, keeps it however often its caller renders, and answers only while the screen is on
 * top. A listener of a feature's own re-registered on every keystroke or skipped that check.
 */
const BACK_OWNED_BY_UI_KIT = [
  {
    name: "react-native",
    importNames: ["BackHandler"],
    message: "Use useAndroidBack(open, close) from @/ui/overlay/useAndroidBack.",
  },
];

/** Controls the kit draws itself. ui/ may use them to build its rows. */
const CONTROLS_OWNED_BY_UI_KIT = [
  {
    name: "react-native",
    importNames: ["Switch"],
    message: "Use ListRow with switchValue from @/ui/list/ListRow; the whole row toggles.",
  },
];

/** The clipboard is written in one place, so every copy behaves the same. Tests may mock it. */
const CLIPBOARD_OWNED_BY_LIB = [
  {
    name: "expo-clipboard",
    message: "Use copyToClipboard (or pasteClipboardText) from @/lib/clipboard; a copy control uses useCopyText.",
  },
];

/** The secure store is opened in one place, so every item keeps this phone's Keychain class. Tests may mock it. */
const SECURE_STORE_OWNED_BY_LIB = [
  {
    name: "expo-secure-store",
    message: "Use secureGet / secureSet / secureDelete from @/lib/storage/secureStore: every item stays on this phone.",
  },
];

/**
 * A canvas's bundled face is read once a session and shared, and a read that fails is tried
 * again; Skia's own hook read it per canvas, and one failed read left that figure without labels.
 */
const SKIA_FACES_READ_ONCE = [
  {
    name: "@shopify/react-native-skia",
    importNames: ["useFont"],
    message: "Use useSkiaFont from @/components/rich/skia/skiaFont: one read a session, tried again when it fails.",
  },
];

const TEST_FILES = ["**/__tests__/**", "**/*.test.ts", "**/*.test.tsx"];

const UI_LEAF = {
  group: ["@/features/*", "@/components/*", "@/contexts/*", "@/hooks/*", "@/app/*"],
  message: "ui/ never imports product code. Pass data and callbacks in as props.",
};

/**
 * lib/math, lib/physics and lib/chemistry are the phone's domain and
 * render-model code: plain data in, plain data out, testable in Node. Screens
 * draw what they return; device adapters live beside their callers.
 */
const DOMAIN_LIB_NO_REACT_NATIVE = [
  {
    name: "react-native",
    message: "Domain libraries stay free of React Native. Put the UI or device part beside its caller.",
  },
];

const DOMAIN_LIB_LEAF = [
  {
    group: ["@/features/*", "@/components/*", "@/app/*", "@/hooks/*", "@/contexts/*"],
    message: "Domain libraries never import product code. Return data; the caller renders it.",
  },
  {
    group: ["expo-*"],
    message: "Domain libraries hold no device code. Put the Expo adapter beside its caller (like lib/clipboard.ts).",
  },
];

/**
 * Domain graphics (math layout, diagrams, plots) and the type scale itself keep raw
 * numbers and colors. Everything else uses lib/theme/type, lib/theme/space, lib/theme/radius,
 * ui/icons/sizes and the theme.
 */
const RAW_DESIGN_VALUES_ALLOWED = [
  "lib/vendor/**",
  "lib/math/**",
  "components/rich/geometry/**",
  "components/rich/FunctionGraphBlock.tsx",
  "components/rich/InteractiveFunctionPlot.tsx",
  "features/chat/components/MathDraftPreview.tsx",
  "lib/graphic.ts",
  // Vega specs for the chart WebView: a pie slice's label is Vega text, not React Native.
  "lib/chart/presentation.ts",
  "lib/theme/type.ts",
];

const DESIGN_TOKEN_RULES = [
  {
    selector: "Property[key.name='fontSize'][value.raw=/^\\d/]",
    message:
      "Use a Type role from lib/theme/type.ts. Raw font sizes belong in that file, or in domain graphics.",
  },
  {
    selector: "Property[key.name='fontWeight']",
    message:
      "Use Weight from lib/theme/type.ts (`...Weight.bold`). It sets the system face with its weight, so every weight comes from one scale.",
  },
  {
    selector:
      "Property[key.name=/^(padding|margin|gap|paddingHorizontal|paddingVertical|marginHorizontal|marginVertical|paddingTop|paddingBottom|paddingLeft|paddingRight|marginTop|marginBottom|marginLeft|marginRight|rowGap|columnGap)$/][value.raw=/^(?!0$|1$|2$)\\d*\\.?\\d+$/]",
    message: "Use a Space token from lib/theme/space.ts. 0, 1, and 2 may stay raw.",
  },
  {
    selector:
      "Property[key.name=/^(borderRadius|borderTopLeftRadius|borderTopRightRadius|borderBottomLeftRadius|borderBottomRightRadius|borderTopStartRadius|borderTopEndRadius|borderBottomStartRadius|borderBottomEndRadius)$/][value.raw=/^(?!0$|1$|2$)\\d*\\.?\\d+$/]",
    message: "Use a Radius token from lib/theme/radius.ts. 0, 1, and 2 may stay raw.",
  },
  {
    selector:
      "JSXOpeningElement[name.name=/Icon$/] > JSXAttribute[name.name='size'] > JSXExpressionContainer > Literal",
    message: "Use an IconSize from ui/icons/sizes.ts.",
  },
  {
    selector: "Property[key.name=/^(minHeight|minWidth|width|height)$/][value.raw='44']",
    message: "A 44pt touch target is Space.minTouch from lib/theme/space.ts.",
  },
];

/**
 * A color written as a value, wherever it sits: a style key, a JSX prop
 * (`<ActivityIndicator color="#FFFFFF">`, `fill`, `placeholderTextColor`), a
 * module constant or a ternary branch. Named inks and rgb()/hsl() strings
 * count too. A color built in a template string breaks on a token that is
 * already rgba(); use withAlpha.
 */
const RAW_COLOR_RULES = [
  {
    selector: "Literal[value=/^(#([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})|(rgb|hsl)a?\\(.*)$/]",
    message:
      "Use a theme color (withAlpha for a tint). Neutral shadow ink is SHADOW_COLOR in lib/theme/shadow.ts; palettes are listed in eslint.config.js.",
  },
  {
    selector: "Literal[value=/^(white|black|red|green|blue|gray|grey|silver|yellow|orange|purple|pink)$/i]",
    message: "Use a theme color. A named ink stays the same in dark mode.",
  },
  {
    selector: "TemplateLiteral[quasis.0.value.raw=/^(#[0-9a-fA-F]{0,6}|(rgb|hsl)a?\\(\\s*)$/]",
    message: "Use a theme color, or withAlpha(theme.x, alpha) for a tint.",
  },
  {
    selector: "TemplateLiteral[quasis.length=2][quasis.0.value.raw=''][quasis.1.value.raw=/^[0-9a-fA-F]{2}$/]",
    message: "Use withAlpha(theme.x, alpha). A hex alpha suffix breaks on a token that is already rgba().",
  },
];

/**
 * Every date and time a person reads goes through lib/datetime/format.ts: the app's
 * language, the user's zone, the phone's 12/24-hour setting, a cached formatter. A
 * direct call wrote the phone's locale (a to-do row said "23:30", its editor "11:30 PM")
 * and built a formatter on every call. lib/datetime itself and tests are exempt.
 */
const DATE_FORMAT_MESSAGE =
  "Format dates and times with formatDate (or formatMinuteOfDay, formatCalendarDay, formatTimeZoneName) from @/lib/datetime/format.";

const DATES_FORMATTED_BY_LIB_DATETIME = [
  { object: "Intl", property: "DateTimeFormat", message: DATE_FORMAT_MESSAGE },
  { object: "Intl", property: "RelativeTimeFormat", message: `${DATE_FORMAT_MESSAGE} Add a relative style there.` },
  { property: "toLocaleDateString", message: DATE_FORMAT_MESSAGE },
  { property: "toLocaleTimeString", message: DATE_FORMAT_MESSAGE },
  {
    property: "toLocaleString",
    message: `${DATE_FORMAT_MESSAGE} A number: numberFormat from @/lib/money/format, in the app's language.`,
  },
];

/**
 * A number on screen goes through numberFormat (lib/money/format.ts): a language tag Intl
 * rejects throws, and that one falls back to English instead.
 */
const NUMBERS_FORMATTED_BY_LIB_MONEY = [
  {
    object: "Intl",
    property: "NumberFormat",
    message: "Format numbers with numberFormat from @/lib/money/format; it falls back when Intl rejects the language.",
  },
];

/**
 * Reanimated hooks and the argument a dependency array would take. The worklets Babel plugin
 * reads a worklet's dependencies from its closure; on native an array passed there is
 * ignored, and a dev build logs "[Reanimated] Dependencies should only be used on the web"
 * for each one. The phone is the only client that runs Reanimated.
 */
const WORKLET_DEPS_ARGUMENT = new Map([
  ["useAnimatedStyle", 1],
  ["useAnimatedProps", 1],
  ["useDerivedValue", 1],
  ["useAnimatedScrollHandler", 1],
  ["useAnimatedReaction", 2],
]);

/**
 * The client's request functions (lib/api/client.ts). Their path is a literal or comes from
 * apiPath / withQuery (lib/api/path.ts), which encode each value: the pre-launch review
 * (B1, 2026-11-27) found a chat link's id `../chats` pasted into a DELETE that Android sent
 * as DELETE /chats.
 */
const API_REQUESTS = new Set(["request", "requestRaw", "requestSse", "requestRevalidated"]);
/** A template that starts like one of our paths: `/chats/…`, `/ws/chats/…`. */
const API_PATH_START = /^\/[a-z]/;

const recallRules = {
  rules: {
    "no-worklet-deps": {
      meta: {
        type: "problem",
        messages: {
          deps: "Reanimated ignores a dependency array on native and warns in dev; the worklet's closure is its dependencies. Drop the array.",
        },
        schema: [],
      },
      create(context) {
        return {
          CallExpression(node) {
            const at = node.callee.type === "Identifier" ? WORKLET_DEPS_ARGUMENT.get(node.callee.name) : undefined;
            if (at !== undefined && node.arguments.length > at) {
              context.report({ node: node.arguments[at], messageId: "deps" });
            }
          },
        };
      },
    },
    "api-path": {
      meta: {
        type: "problem",
        messages: {
          raw: "Build an API path with apiPath`/chats/${id}` and withQuery from @/lib/api/path: a raw value can climb out of its route (`../chats` made DELETE /chats).",
        },
        schema: [],
      },
      create(context) {
        const isBuilt = (node) =>
          (node.type === "TemplateLiteral" && node.expressions.length > 0) ||
          (node.type === "BinaryExpression" && node.operator === "+");
        return {
          CallExpression(node) {
            const path = node.arguments[0];
            if (node.callee.type === "Identifier" && API_REQUESTS.has(node.callee.name) && path && isBuilt(path)) {
              context.report({ node: path, messageId: "raw" });
            }
          },
          // A path built ahead of its call (`const path = \`/chats/${id}\``) is as raw, and so is
          // one after an origin (`\`${getApiUrl()}/attachments/${id}/file\``): any part that
          // starts like one of our paths and has a value after it.
          TemplateLiteral(node) {
            if (node.parent.type === "TaggedTemplateExpression") return;
            const raw = node.quasis.some((quasi, index) =>
              index < node.expressions.length && API_PATH_START.test(quasi.value.cooked ?? ""));
            if (raw) context.report({ node, messageId: "raw" });
          },
        };
      },
    },
  },
};

/** Palettes and drawn data keep their own colors. */
const RAW_COLORS_ALLOWED = [
  "lib/theme/colors.ts",
  "lib/theme/accent.ts",
  "lib/theme/shadow.ts",
  // Syntax colors, one set per scheme.
  "lib/codeHighlight.ts",
  // Scene data: CPK atom colors, the fluid tint.
  "lib/chemistry/**",
  "lib/physics/**",
  // Light defaults for the document handed to the system browser.
  "lib/preview/openHtmlPreview.ts",
  // Mask luminance: white keeps the shape, black cuts the mark out.
  "ui/icons/custom.tsx",
];

module.exports = defineConfig([
  expoConfig,
  {
    ignores: ["dist/*", "vendor/**", ".expo/**"],
  },
  {
    files: ["**/*.{ts,tsx}"],
    plugins: { recall: recallRules },
    rules: { "recall/no-worklet-deps": "error" },
  },
  {
    files: ["**/*.{ts,tsx}"],
    ignores: TEST_FILES,
    rules: { "recall/api-path": "error" },
  },
  {
    files: ["**/*.{ts,tsx}"],
    ignores: TEST_FILES,
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            ...REPLACED_BY_UI_KIT,
            ...POPUPS_OWNED_BY_UI_KIT,
            ...BACK_OWNED_BY_UI_KIT,
            ...CONTROLS_OWNED_BY_UI_KIT,
            ...CLIPBOARD_OWNED_BY_LIB,
            ...SECURE_STORE_OWNED_BY_LIB,
            ...SKIA_FACES_READ_ONCE,
          ],
        },
      ],
      // Import cycles are caught by lib/__tests__/importCycles.test.ts, which,
      // unlike import/no-cycle, also sees type-only imports.
      "@typescript-eslint/no-explicit-any": "error",
    },
  },
  {
    files: ["lib/{math,physics,chemistry}/**/*.{ts,tsx}"],
    ignores: TEST_FILES,
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [...REPLACED_BY_UI_KIT, ...DOMAIN_LIB_NO_REACT_NATIVE, ...SECURE_STORE_OWNED_BY_LIB],
          patterns: DOMAIN_LIB_LEAF,
        },
      ],
    },
  },
  {
    files: TEST_FILES,
    rules: {
      "no-restricted-imports": ["error", { paths: REPLACED_BY_UI_KIT }],
    },
  },
  {
    // The UI kit is a dependency leaf: tokens and helpers from lib/ only.
    files: ["ui/**/*.{ts,tsx}"],
    ignores: TEST_FILES,
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            ...REPLACED_BY_UI_KIT, ...POPUPS_OWNED_BY_UI_KIT, ...BACK_OWNED_BY_UI_KIT, ...CLIPBOARD_OWNED_BY_LIB,
            ...SECURE_STORE_OWNED_BY_LIB,
          ],
          patterns: [UI_LEAF],
        },
      ],
    },
  },
  {
    // The one place that may open a native Modal or Alert, or listen for Android Back.
    files: ["ui/overlay/**/*.{ts,tsx}"],
    ignores: TEST_FILES,
    rules: {
      "no-restricted-imports": [
        "error",
        { paths: [...REPLACED_BY_UI_KIT, ...CLIPBOARD_OWNED_BY_LIB, ...SECURE_STORE_OWNED_BY_LIB], patterns: [UI_LEAF] },
      ],
    },
  },
  {
    // The one place that writes and reads the clipboard.
    files: ["lib/clipboard.ts"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            ...REPLACED_BY_UI_KIT, ...POPUPS_OWNED_BY_UI_KIT, ...BACK_OWNED_BY_UI_KIT, ...CONTROLS_OWNED_BY_UI_KIT,
            ...SECURE_STORE_OWNED_BY_LIB,
          ],
        },
      ],
    },
  },
  {
    // The one place that opens the secure store.
    files: ["lib/storage/secureStore.ts"],
    rules: {
      "no-restricted-imports": [
        "error",
        {
          paths: [
            ...REPLACED_BY_UI_KIT, ...POPUPS_OWNED_BY_UI_KIT, ...BACK_OWNED_BY_UI_KIT, ...CONTROLS_OWNED_BY_UI_KIT,
            ...CLIPBOARD_OWNED_BY_LIB,
          ],
        },
      ],
    },
  },
  {
    rules: {
      // Expo SDK 56 enables React Compiler hook rules that flag common RN patterns.
      "react-hooks/refs": "off",
      "react-hooks/set-state-in-effect": "off",
      "react-hooks/preserve-manual-memoization": "off",
      "react/no-unescaped-entities": "off",
    },
  },
  {
    // Refs are read in callbacks and effects, never while rendering (code-health audit
    // CLAR-04): a render React throws away must not leak its values. The latest value a
    // callback needs is `useLatestRef` (lib/latestRef.ts). A gesture builder's callbacks and
    // a few render caches say why at their own `eslint-disable`.
    files: ["**/*.{ts,tsx}"],
    ignores: TEST_FILES,
    rules: {
      "react-hooks/refs": "error",
    },
  },
  {
    files: ["**/*.{ts,tsx}"],
    ignores: [...TEST_FILES, "lib/datetime/**"],
    rules: {
      "no-restricted-properties": ["error", ...DATES_FORMATTED_BY_LIB_DATETIME, ...NUMBERS_FORMATTED_BY_LIB_MONEY],
    },
  },
  {
    files: ["lib/money/format.ts"],
    rules: { "no-restricted-properties": ["error", ...DATES_FORMATTED_BY_LIB_DATETIME] },
  },
  {
    files: ["**/*.{ts,tsx}"],
    ignores: [...TEST_FILES, ...RAW_DESIGN_VALUES_ALLOWED],
    rules: { "no-restricted-syntax": ["error", ...DESIGN_TOKEN_RULES, ...RAW_COLOR_RULES] },
  },
  {
    // Palettes keep their colors and still take the size, spacing and radius tokens.
    files: RAW_COLORS_ALLOWED,
    ignores: [...TEST_FILES, ...RAW_DESIGN_VALUES_ALLOWED],
    rules: { "no-restricted-syntax": ["error", ...DESIGN_TOKEN_RULES] },
  },
]);
