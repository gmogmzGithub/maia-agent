import type { Metadata, Viewport } from "next";
import IPhoneShell from "@/shared/iphone/Shell";

export const metadata: Metadata = { robots: { index: false, follow: false } };
export const viewport: Viewport = { viewportFit: "cover" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return <IPhoneShell>{children}</IPhoneShell>;
}
