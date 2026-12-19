import { Component, type ErrorInfo, type ReactNode } from "react";

import { type BoundaryArea, reportBoundaryError } from "@/lib/sentry";

type Props = {
  /** What the crash is reported as (`reportBoundaryError`); never what was drawn. */
  area: BoundaryArea;
  /** A new key starts clean: a reused row showing another message, a fence with a new body. */
  resetKey: string;
  /** Drawn in place of the children once they threw. */
  fallback: ReactNode;
  /** Reports the crash in place of `reportBoundaryError` (a fence's own, throttled report). */
  report?: (error: Error, componentStack: string | null | undefined) => void;
  children: ReactNode;
};

type State = { failed: boolean; resetKey: string };

/**
 * Keeps a render error inside one part of the screen (a reply, one block of it, a chat row,
 * the follow-up questions under a reply, the composer's drawn maths and its live value, the HTML
 * preview): that part draws its fallback until its `resetKey` changes, and the crash goes to
 * Sentry once. A development build also logs it; a release build logs nothing.
 * A route's crash is Expo Router's `ErrorBoundary` (`ScreenErrorBoundary`), not this.
 */
export class ResettableErrorBoundary extends Component<Props, State> {
  state: State = { failed: false, resetKey: this.props.resetKey };

  static getDerivedStateFromError(): Pick<State, "failed"> {
    return { failed: true };
  }

  static getDerivedStateFromProps(props: Props, state: State): State | null {
    return props.resetKey === state.resetKey ? null : { failed: false, resetKey: props.resetKey };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    if (__DEV__) {
      console.warn(`[ErrorBoundary:${this.props.area}]`, error.message, error.stack);
    }
    if (this.props.report) this.props.report(error, info.componentStack);
    else reportBoundaryError(this.props.area, error, info.componentStack);
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}
