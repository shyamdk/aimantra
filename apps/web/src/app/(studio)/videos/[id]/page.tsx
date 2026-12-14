import { Research } from "@/components/Research";

export const metadata = { title: "Video" };

export default async function VideoPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <Research id={id} />;
}
