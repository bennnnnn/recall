import { Space } from "@/lib/theme/space";

/** The share of a message's row that the user's own messages may take. */
export const USER_COLUMN = 0.82;

/** The widest a line can be inside the user's bubble. */
export function userBubbleRoom(screenWidth: number): number {
  return (screenWidth - 2 * Space.md) * USER_COLUMN - 2 * Space.sm;
}
