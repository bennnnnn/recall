import { StyleSheet } from "react-native";
import { act, fireEvent, render, screen } from "@testing-library/react-native";

import { HomeContent } from "@/features/home/components/HomeContent";
import { AA, compositeOver, contrastRatio, SCHEME_ACCENTS } from "@/lib/__tests__/support/contrast";
import { DEFAULT_ACCENT } from "@/lib/accent";
import { setAccentSnapshot } from "@/lib/accentRuntime";
import { themeFor } from "@/lib/theme";

let mockOverdue: { id: string; content: string; due_at: string } | undefined;
let mockScheme: "light" | "dark" = "light";

jest.mock("@/lib/colorScheme", () => ({ useResolvedColorScheme: () => mockScheme }));

const mockDismiss = jest.fn();
const mockSetTodos = jest.fn();
const mockRefresh = jest.fn();
const mockMarkDone = jest.fn();
const mockToast = { success: jest.fn(), info: jest.fn(), error: jest.fn() };
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => mockToast }));

jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ user: { id: "user-1", reminder_lead_minutes: 15 }, token: "token-1" }),
}));
jest.mock("@/features/todos/hooks/useTodosActions", () => ({
  useTodosActions: () => ({ handleMarkDone: (...args: unknown[]) => mockMarkDone(...args) }),
}));
jest.mock("@/features/todos/context/TodosContext", () => ({
  useTodos: () => ({
    todos: [],
    setTodos: mockSetTodos,
    refresh: mockRefresh,
    loading: false,
    remindersReady: true,
    homeNudgeDismissed: new Set<string>(),
    dismissReminderNudge: mockDismiss,
  }),
}));
jest.mock("@/features/home/model/homeWelcome", () => ({
  homeGreeting: () => ({ hello: "Hi, Bini", question: "What are you working on?" }),
}));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));
jest.mock("@/features/home/model/overdueLabel", () => ({ overdueLabel: () => "Was due Tuesday" }));
jest.mock("@/features/todos/model/homeUrgentTodos", () => ({
  firstOverdueHomeTodo: () => mockOverdue,
}));
jest.mock("expo-router", () => ({ useRouter: () => ({ push: jest.fn() }) }));

beforeEach(() => {
  mockOverdue = undefined;
  jest.clearAllMocks();
  mockMarkDone.mockResolvedValue(true);
});

afterEach(async () => {
  mockScheme = "light";
  await act(async () => setAccentSnapshot(DEFAULT_ACCENT));
});

it("shows the greeting without starter chips", async () => {
  const view = await render(<HomeContent composerActive={false} />);
  expect(await view.findByText("Hi, Bini")).toBeTruthy();
  expect(view.queryByText("Help me think")).toBeNull();
  expect(view.queryByText("What can you do?")).toBeNull();
});

it("greets in two lines at the top: hi in the accent, the question in grey; no icon or subtitle", async () => {
  const view = await render(<HomeContent composerActive={false} />);
  const greeting = await view.findByRole("header");
  expect(greeting.props.accessibilityLabel).toBe("Hi, Bini. What are you working on?");
  expect(view.getByText("What are you working on?")).toBeTruthy();
  expect(view.queryByText("chat.home.subtitle")).toBeNull();
  expect(view.queryByText("app.name")).toBeNull();
  const root = screen.root;
  if (!root) throw new Error("nothing rendered");
  expect(root.queryAll((node) => node.props.source != null)).toHaveLength(0);
  // Pinned to the top: centred in the free space, it jumped when the keyboard opened. The
  // greeting is the home's first child, and nothing above it centres or pushes it down.
  const home = greeting.parent;
  expect(home?.children[0]).toBe(greeting);
  for (let node = home; node; node = node.parent) {
    expect(StyleSheet.flatten(node.props.style ?? {}).justifyContent).not.toBe("center");
  }
});

/** WCAG 1.4.3: the greeting is large text (32pt semibold), 3:1 on the page. */
const LARGE_TEXT = 3;

it.each(SCHEME_ACCENTS)("%s %s: both lines read 3:1 on the page", async (scheme, accent) => {
  mockScheme = scheme;
  await act(async () => setAccentSnapshot(accent));
  const failures: string[] = [];
  const C = themeFor(scheme, accent);
  const ui = await render(<HomeContent composerActive={false} />);
  const ink = (words: string) => String(StyleSheet.flatten(ui.getByText(words).props.style).color);
  expect({ hello: ink("Hi, Bini"), question: ink("What are you working on?") })
    .toEqual({ hello: C.primary, question: C.textTertiary });
  for (const [what, fg] of [["hello", C.primary], ["question", C.textTertiary]] as const) {
    const ratio = contrastRatio(fg, C.bg);
    if (ratio < LARGE_TEXT) failures.push(`${what} ${ratio.toFixed(2)}`);
  }
  await ui.unmount();
  expect(failures).toEqual([]);
});

it("hides the greeting while the composer is in use", async () => {
  const view = await render(<HomeContent composerActive={false} />);
  expect(await view.findByText("Hi, Bini")).toBeTruthy();

  await view.rerender(<HomeContent composerActive />);

  expect(view.queryByText("Hi, Bini")).toBeNull();
});

it("keeps one overdue reminder, said as when it was due, with no alarm heading", async () => {
  mockOverdue = {
    id: "todo-1",
    content: "Pay rent",
    due_at: "2026-07-01T12:00:00.000Z",
  };
  const view = await render(<HomeContent composerActive={false} />);
  expect(await view.findByText("Pay rent")).toBeTruthy();
  expect(view.getByText("Was due Tuesday")).toBeTruthy();
  expect(view.queryByText("chat.home.overdue")).toBeNull();
});

/** Moves the clock past the moment a new card ignores presses. */
function afterCardSettles(): void {
  const later = Date.now() + 1_000;
  jest.spyOn(Date, "now").mockReturnValue(later);
}

afterEach(() => jest.restoreAllMocks());

it("Later takes the reminder off the home and leaves the to-do as it is", async () => {
  mockOverdue = { id: "todo-1", content: "Pay rent", due_at: "2026-07-01T12:00:00.000Z" };
  const view = await render(<HomeContent composerActive={false} />);
  afterCardSettles();
  await act(async () => {
    fireEvent.press(view.getByLabelText("chat.home.reminder_later"));
  });
  expect(mockDismiss).toHaveBeenCalledWith("todo-1");
  expect(mockMarkDone).not.toHaveBeenCalled();
  expect(mockToast.info).toHaveBeenCalledWith("chat.home.reminder_later_toast", { icon: "clock" });
});

it("Done is Schedule's own tick: tracked, put back with an error when the save fails", async () => {
  mockOverdue = { id: "todo-1", content: "Pay rent", due_at: "2026-07-01T12:00:00.000Z" };
  const view = await render(<HomeContent composerActive={false} />);
  afterCardSettles();
  await act(async () => {
    fireEvent.press(view.getByLabelText("chat.home.reminder_done"));
  });
  expect(mockMarkDone).toHaveBeenCalledWith(["todo-1"]);
  expect(mockDismiss).not.toHaveBeenCalled();
  expect(mockToast.success).toHaveBeenCalledWith("chat.home.reminder_done_toast", { icon: "check" });
});

it("a Done that failed to save says nothing more: its error was already shown", async () => {
  mockOverdue = { id: "todo-1", content: "Pay rent", due_at: "2026-07-01T12:00:00.000Z" };
  mockMarkDone.mockResolvedValue(false);
  const view = await render(<HomeContent composerActive={false} />);
  afterCardSettles();
  await act(async () => {
    fireEvent.press(view.getByLabelText("chat.home.reminder_done"));
  });
  expect(mockToast.success).not.toHaveBeenCalled();
});

it("the second tap of a double tap does not tick off the reminder that took the card's place", async () => {
  mockOverdue = { id: "todo-1", content: "Pay rent", due_at: "2026-07-01T12:00:00.000Z" };
  const view = await render(<HomeContent composerActive={false} />);
  afterCardSettles();
  await act(async () => {
    fireEvent.press(view.getByLabelText("chat.home.reminder_done"));
  });
  mockOverdue = { id: "todo-2", content: "Call Sam", due_at: "2026-07-02T12:00:00.000Z" };
  await view.rerender(<HomeContent composerActive={false} />);
  expect(view.getByText("Call Sam")).toBeTruthy();
  await act(async () => {
    fireEvent.press(view.getByLabelText("chat.home.reminder_done"));
    fireEvent.press(view.getByLabelText("chat.home.reminder_later"));
  });
  expect(mockMarkDone.mock.calls).toEqual([[["todo-1"]]]);
  expect(mockDismiss).not.toHaveBeenCalled();
});

it("a screen reader reaches the card, Later and Done one by one", async () => {
  mockOverdue = { id: "todo-1", content: "Pay rent", due_at: "2026-07-01T12:00:00.000Z" };
  const view = await render(<HomeContent composerActive={false} />);
  const open = view.getByLabelText("Pay rent. Was due Tuesday");
  for (const label of ["chat.home.reminder_later", "chat.home.reminder_done"]) {
    const button = view.getByLabelText(label);
    for (let node = button.parent; node; node = node.parent) expect(node).not.toBe(open);
  }
});

/** WCAG 1.4.11: a mark that carries meaning needs 3:1 on its plane. */
const NON_TEXT = 3;

// A calm card, not an alarm: the page's own surface with a hairline, a small warning dot,
// and the due line in secondary ink. Every word reads AA on the plane it sits on.
it.each(SCHEME_ACCENTS)(
  "%s %s: the overdue card is calm, AA for its words and 3:1 for its dot",
  async (scheme, accent) => {
    mockScheme = scheme;
    mockOverdue = { id: "todo-1", content: "Pay rent", due_at: "2026-07-01T12:00:00.000Z" };
    await act(async () => setAccentSnapshot(accent));
    const failures: string[] = [];
    const C = themeFor(scheme, accent);
    const ui = await render(<HomeContent composerActive={false} />);
    const card = ui.getByTestId("home-overdue-card");
    const cardStyle = StyleSheet.flatten(card.props.style);
    expect({ fill: cardStyle.backgroundColor, border: cardStyle.borderColor }).toEqual({ fill: C.surface, border: C.border });
    const plane = compositeOver(String(cardStyle.backgroundColor), C.bg);
    const ink = (words: string) => String(StyleSheet.flatten(ui.getByText(words).props.style).color);
    const done = ui.getByLabelText("chat.home.reminder_done");
    const donePlane = compositeOver(String(StyleSheet.flatten(done.props.style).backgroundColor), plane);
    const [dot] = card.queryAll((node) => StyleSheet.flatten(node.props.style ?? {}).backgroundColor === C.warning);
    if (!dot) throw new Error("no warning dot on the card");
    const pairs: [string, string, string, number][] = [
      ["title", ink("Pay rent"), plane, AA],
      ["due", ink("Was due Tuesday"), plane, AA],
      ["later", ink("chat.home.reminder_later"), plane, AA],
      ["done", ink("chat.home.reminder_done"), donePlane, AA],
      ["dot", String(StyleSheet.flatten(dot.props.style).backgroundColor), plane, NON_TEXT],
    ];
    for (const [what, fg, bg, floor] of pairs) {
      const ratio = contrastRatio(fg, bg);
      if (ratio < floor) failures.push(`${what} ${ratio.toFixed(2)}`);
    }
    await ui.unmount();
    expect(failures).toEqual([]);
  },
);
