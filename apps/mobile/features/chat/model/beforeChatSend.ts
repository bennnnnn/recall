/** The Send continuation must follow the window it started in. */
export function beforeChatSend(
  { newerPage, jumpToLatest, preferLatest }: { newerPage: unknown; jumpToLatest: () => Promise<boolean>; preferLatest: () => void },
  scrollToLatest: () => void,
) {
  return async () => {
    if (newerPage) {
      if (await jumpToLatest() === false) return false;
    } else preferLatest();
    scrollToLatest();
    return true;
  };
}
