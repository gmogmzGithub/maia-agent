"use client";

import { createContext, useContext } from "react";

export const BrowserHandoff = createContext<(path: string) => boolean>(() => false);

export function useBrowserHandoff() {
  return useContext(BrowserHandoff);
}
