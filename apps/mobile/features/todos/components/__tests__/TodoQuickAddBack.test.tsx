/**
 * Android Back on a new to-do, through the real embedded Sheet: one listener for the whole
 * sheet however much is typed, and Back closes the category picker before the sheet.
 */
import { act, fireEvent, render } from "@testing-library/react-native";

import { fakeAndroidBack } from "@/components/__tests__/support/androidBack";
import { TodoQuickAdd } from "@/features/todos/components/TodoQuickAdd";

jest.mock("@/lib/i18n", () => ({
  __esModule: true,
  default: { t: (key: string) => key },
  ensureLocale: jest.fn(),
}));
jest.mock("@/lib/theme/reduceMotion", () => ({ useReduceMotion: () => false }));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn(), selection: jest.fn() }));
jest.mock("react-native-safe-area-context", () => ({ useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }) }));

// The picker is a Modal of its own on a phone; in Jest it sits beside the embedded sheet,
// whose accessibilityViewIsModal hides it from default queries.
const picker = { includeHiddenElements: true };

describe("TodoQuickAdd and Android Back", () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("keeps one listener while typing, and closes the picker before the sheet", async () => {
    const back = fakeAndroidBack();
    const onClose = jest.fn();
    const ui = await render(<TodoQuickAdd visible saving={false} todos={[]} onClose={onClose} onSave={jest.fn()} />);
    await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Buy");
    await fireEvent.changeText(ui.getByTestId("todo-quick-add-input"), "Buy milk");
    expect(back.listening()).toBe(1);

    await fireEvent.press(ui.getByLabelText("todos.category_label"));
    expect(ui.queryByLabelText("todos.category_work", picker)).toBeTruthy();
    await act(async () => {
      expect(back.press()).toBe(true);
    });
    expect(ui.queryByLabelText("todos.category_work", picker)).toBeNull();
    expect(onClose).not.toHaveBeenCalled();

    await act(async () => {
      expect(back.press()).toBe(true);
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
