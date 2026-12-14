import { Placeholder } from "@/components/Placeholder";
import { TeamSettings } from "@/components/TeamSettings";

export const metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <div className="space-y-10">
      <Placeholder href="/settings" />
      <TeamSettings />
    </div>
  );
}
