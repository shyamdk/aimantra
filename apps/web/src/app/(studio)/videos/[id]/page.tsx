import { Suspense } from "react";

import { VideoPage as Video } from "@/components/VideoPage";

export const metadata = { title: "Video" };

type Params = Promise<{ id: string }>;

/** The id is request data: read it inside Suspense so the shell can still be prerendered. */
async function VideoById({ params }: { params: Params }) {
  const { id } = await params;
  return <Video id={id} />;
}

export default function VideoPage({ params }: { params: Params }) {
  return (
    <Suspense fallback={<p className="text-zinc-500">Loading…</p>}>
      <VideoById params={params} />
    </Suspense>
  );
}
