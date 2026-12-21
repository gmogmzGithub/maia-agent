"use client";

import { useState, type ComponentProps, type ReactNode } from "react";

export function usePublicPhoto(source: string | undefined) {
  const [failedSource, setFailedSource] = useState<string>();
  return {
    unavailable: !source || source === failedSource,
    markFailed: () => setFailedSource(source),
    retry: () => setFailedSource(undefined),
  };
}

export default function PublicPhoto({ src, fallback, ...props }: Omit<
  ComponentProps<"img">, "src" | "onError"
> & { src?: string; fallback: ReactNode }) {
  const photo = usePublicPhoto(src);
  return photo.unavailable ? fallback : <img key={src} {...props} src={src} onError={photo.markFailed} />;
}
