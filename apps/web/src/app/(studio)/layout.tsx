import { StudioShell } from "@/components/StudioShell";

const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME ?? "AI Mantra";

/** Every studio screen: needs a signed-in person (F1). The sign-in page sits outside this group. */
export default function StudioLayout({ children }: { children: React.ReactNode }) {
  return <StudioShell appName={APP_NAME}>{children}</StudioShell>;
}
