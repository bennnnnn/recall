/**
 * Under the home's greeting: a new account's first-run starters, out of the way while the
 * keyboard or the maths pad is up (the pad leaves no room for them), then the last-chat card.
 */
import { HomeStarters } from "@/features/home/components/HomeStarters";
import { LastChatCard } from "@/features/chat/components/LastChatCard";
import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { useFirstRunStarters } from "@/features/chat/model/firstRunStarters";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";

type Props = {
  /** Opens the scanner; without it the starters leave their scan row out. */
  onOpenScanner?: () => void;
  /** The maths pad is open. */
  padOpen?: boolean;
};

export function HomeFoot({ onOpenScanner, padOpen = false }: Props) {
  const starters = useFirstRunStarters();
  // Always listening, so the keyboard is known before the starters would first paint.
  const keyboardUp = useKeyboardHeight() > 0;
  const draft = useComposerDraftApiOptional();
  return (
    <>
      {starters.shown && !keyboardUp && !padOpen && draft ? (
        <HomeStarters onScan={onOpenScanner} onAsk={(text) => draft.setInput(text)} onHide={starters.hide} />
      ) : null}
      <LastChatCard />
    </>
  );
}
