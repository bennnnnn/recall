import { createListenerSet, createValueStore } from "@/lib/listenerSet";

/**
 * A touch held by something under it (a maths key showing its choices): its slide opens no
 * drawer. Apart from `drawer.ts`, so a key brings in none of the drawer's chat code.
 */
const heldTouch = createListenerSet();

export const keepTouchFromDrawer = heldTouch.emit;
export const onTouchHeld = heldTouch.subscribe;

/** A live talk call has the whole screen, its chat showing or not: no slide opens the drawer. */
export const drawerHeld = createValueStore(false);
