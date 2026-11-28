import { useCallback, useEffect, useRef, useState } from "react";

import type { Todo } from "@/lib/api";

/** How long a ticked to-do stays struck through in its place before it moves to Completed. */
export const LINGER_MS = 1500;

const NONE: ReadonlySet<string> = new Set();

/**
 * A to-do ticked on the list stays where it was, struck through, for a moment, then moves
 * to Completed: the user sees it done, and a mistaken tap can be undone where it was made.
 * `lingering` holds those to-dos; the list keeps them in their own section meanwhile.
 * Unticking one (or ticking it again) ends its moment at once.
 */
export function useLingeringTicks(
  toggle: (todo: Todo) => Promise<unknown>,
  /** Just before a ticked to-do leaves its place for Completed: the list readies a slide. */
  beforeMove?: () => void,
) {
  const [lingering, setLingering] = useState<ReadonlySet<string>>(NONE);
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());

  useEffect(() => {
    const pending = timers.current;
    return () => {
      for (const timer of pending.values()) clearTimeout(timer);
      pending.clear();
    };
  }, []);

  const release = useCallback((id: string) => {
    const timer = timers.current.get(id);
    if (timer) clearTimeout(timer);
    timers.current.delete(id);
    setLingering((current) => {
      if (!current.has(id)) return current;
      const next = new Set(current);
      next.delete(id);
      return next;
    });
  }, []);

  const onToggle = useCallback((todo: Todo) => {
    release(todo.id);
    if (!todo.checked) {
      setLingering((current) => new Set(current).add(todo.id));
      timers.current.set(todo.id, setTimeout(() => {
        beforeMove?.();
        release(todo.id);
      }, LINGER_MS));
    }
    void toggle(todo);
  }, [toggle, release, beforeMove]);

  return { lingering, onToggle };
}
