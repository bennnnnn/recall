import { Chip } from "@/ui/controls/Chip";

type Props = {
  /** "No time", "No date". */
  label: string;
  /** On: the value is none, a lit chip. Off: a grey chip, a switch not on yet. */
  selected: boolean;
  onPress: () => void;
  testID?: string;
};

/**
 * A picker's "none" switch (a clock's No time, a calendar's No date): a grey chip while it is
 * off and a value is picked, lit while it is on; a screen reader hears it as a switch, on or
 * off. Its picker decides what OK does with it.
 */
export function NoValueChoice({ label, selected, onPress, testID }: Props) {
  return (
    <Chip
      accessibilityRole="switch"
      accessibilityLabel={label}
      label={label}
      selected={selected}
      muted
      onPress={onPress}
      testID={testID}
    />
  );
}
