import { Suspense } from "react";

import { SignIn } from "@/components/SignIn";

export const metadata = { title: "Sign in" };

const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME ?? "AI Mantra";

export default function SignInPage() {
  return (
    <main className="flex flex-1 items-center justify-center p-6">
      <Suspense>
        <SignIn appName={APP_NAME} />
      </Suspense>
    </main>
  );
}
