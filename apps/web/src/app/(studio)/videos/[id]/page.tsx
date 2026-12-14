import { Suspense } from "react";

import { Research } from "@/components/Research";

export const metadata = { title: "Video" };

type Params = Promise<{ id: string }>;

/** The id is request data: read it inside Suspense so the shell can still be prerendered. */
async function VideoById({ params }: { params: Params }) {
  const { id } = await params;
  return <Research id={id} />;
}

export default function VideoPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<p className="text-zinc-500">Loading…</p>}>
      <VideoById params={params} />
    </Suspense>
  );
}
