/** All transfers of this sign-in, including ones a change of chat has hidden. */
const active = new Set<AbortController>();

export function accountTransfer() {
  const controller = new AbortController();
  active.add(controller);
  return { controller, release: () => active.delete(controller) };
}

export function cancelAccountTransfers(): void {
  for (const controller of active) controller.abort();
  active.clear();
}
