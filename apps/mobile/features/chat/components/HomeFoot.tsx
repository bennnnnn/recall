/**
 * The foot of the home, above the composer: a new account's first-run starters (out of the way
 * while the keyboard is up for the user's own words), and the last-chat card.
 */
import { HomeStarters } from "@/features/home/components/HomeStarters";
import { LastChatCard } from "@/features/chat/components/LastChatCard";
import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { useFirstRunStarters } from "@/features/chat/model/firstRunStarters";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";

type Props = {
  /** Opens the scanner; without it the starters leave their scan row out. */
  onOpenScanner?: () => void;
};

export function HomeFoot({ onOpenScanner }: Props) {
  const starters = useFirstRunStarters();
  const keyboardUp = useKeyboardHeight(starters.shown) > 0;
  const draft = useComposerDraftApiOptional();
  return (
    <>
      {starters.shown && !keyboardUp && draft ? (
        <HomeStarters onScan={onOpenScanner} onAsk={(text) => draft.setInput(text)} onHide={starters.hide} />
      ) : null}
      <LastChatCard />
    </>
  );
}
