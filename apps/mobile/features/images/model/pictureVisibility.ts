import { createContext } from "react";

import { createValueStore } from "@/lib/listenerSet";

export const PictureVisibility = createContext(createValueStore(true));
export const PictureScreenActive = createContext(true);
