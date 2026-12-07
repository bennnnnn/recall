import { act, fireEvent, render } from "@testing-library/react-native";

import Onboarding from "@/features/auth/screens/OnboardingScreen";
import { SLIDES } from "@/features/auth/components/landing/FeatureShowcase";
import { AUTOPLAY_MS } from "@/features/auth/components/landing/useSlideAutoplay";

const mockCompleteOnboarding = jest.fn(async () => {});
const mockReplace = jest.fn();
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ onboarded: false, completeOnboarding: mockCompleteOnboarding }),
}));
let mockFocused = true;
jest.mock("expo-router", () => ({
  Redirect: () => null,
  useIsFocused: () => mockFocused,
  useRouter: () => ({ replace: mockReplace }),
}));
jest.mock("@/features/billing/model/welcomePlans", () => ({
  offerPlansAfterSignIn: jest.fn(async () => {}),
}));
const mockReportError = jest.fn();
jest.mock("@/lib/reportRecoverableError", () => ({
  reportRecoverableError: (_feedback: unknown, message: string) => mockReportError(message),
}));

beforeEach(() => {
  jest.useFakeTimers();
  mockFocused = true;
  mockCompleteOnboarding.mockClear();
  mockReplace.mockClear();
});
afterEach(() => jest.useRealTimers());

async function landing() {
  const screen = await render(<Onboarding />);
  await act(async () => {
    fireEvent(screen.getByTestId("landing-showcase"), "layout", {
      nativeEvent: { layout: { width: 360, height: 500 } },
    });
  });
  return screen;
}

function shownSlide(screen: Awaited<ReturnType<typeof render>>) {
  return SLIDES.findIndex(
    (slide) => screen.getByLabelText(slide.titleKey).props.accessibilityState?.selected,
  );
}

it("one Get started button, the same on every slide, goes on to sign-in", async () => {
  const screen = await landing();
  expect(screen.getByText("onboarding.headline")).toBeOnTheScreen();
  expect(screen.queryByText("app.name")).toBeNull();
  for (let slide = 0; slide < SLIDES.length; slide++) {
    expect(shownSlide(screen)).toBe(slide);
    expect(screen.getByText("onboarding.get_started")).toBeOnTheScreen();
    expect(screen.getByRole("button", { name: "onboarding.get_started" })).toBeOnTheScreen();
    await act(async () => {
      jest.advanceTimersByTime(AUTOPLAY_MS);
    });
  }
  expect(shownSlide(screen)).toBe(0);
  await act(async () => {
    fireEvent.press(screen.getByText("onboarding.get_started"));
  });
  expect(mockCompleteOnboarding).toHaveBeenCalledTimes(1);
  expect(mockReplace).toHaveBeenCalledWith("/login");
});

it("Get started on the first slide goes on to sign-in at once", async () => {
  const screen = await landing();
  await act(async () => {
    fireEvent.press(screen.getByText("onboarding.get_started"));
  });
  expect(mockCompleteOnboarding).toHaveBeenCalledTimes(1);
  expect(mockReplace).toHaveBeenCalledWith("/login");
});

it("says it could not continue, and stays, when finishing fails", async () => {
  const screen = await landing();
  mockCompleteOnboarding.mockRejectedValueOnce(new Error("offline"));
  await act(async () => {
    fireEvent.press(screen.getByText("onboarding.get_started"));
  });
  expect(mockReportError).toHaveBeenCalledWith("onboarding.finish_failed");
  expect(mockReplace).not.toHaveBeenCalled();
});

it("the slides stop turning while another screen covers the landing", async () => {
  mockFocused = false;
  const screen = await landing();
  await act(async () => {
    jest.advanceTimersByTime(AUTOPLAY_MS * 5);
  });
  expect(shownSlide(screen)).toBe(0);
});
