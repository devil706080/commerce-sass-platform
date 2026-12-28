import { getProductImages, mediaReference } from "@/lib/catalogue";
import { mediaTenantContext } from "@/lib/tenant";

const responseHeaders = {
  "Cache-Control": "private, no-store",
  "X-Content-Type-Options": "nosniff",
};

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  try {
    const params = new URL(request.url).searchParams;
    const image = params.get("image");
    if (params.size && (params.size !== 1 || !image || !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(image))) {
      return new Response(null, { status: 400, headers: responseHeaders });
    }
    const images = await getProductImages(id);
    const selected = image ? images.find(item => item.id === image) : images.find(item => mediaReference.test(item.url));
    const asset = selected && mediaReference.exec(selected.url)?.[1];
    if (!asset) return new Response(null, { status: 404, headers: responseHeaders });

    const base = process.env.MEDIA_API_INTERNAL_URL;
    if (!base) return new Response(null, { status: 503, headers: responseHeaders });
    const media = await fetch(`${base.replace(/\/$/, "")}/api/v1/store/media/${asset}/content`, {
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(5000),
      headers: { "X-Tenant-Context": await mediaTenantContext() },
    });
    if (!media.ok || media.headers.get("content-type") !== "image/webp" || !media.body) {
      await media.body?.cancel();
      return new Response(null, { status: media.status === 404 ? 404 : 503, headers: responseHeaders });
    }
    return new Response(media.body, {
      headers: { ...responseHeaders, "Content-Type": "image/webp", "Content-Disposition": "inline",
        "Content-Security-Policy": "default-src 'none'; sandbox" },
    });
  } catch (error) {
    if (error instanceof Error && error.message === "Product not found") {
      return new Response(null, { status: 404, headers: responseHeaders });
    }
    return new Response(null, { status: 503, headers: responseHeaders });
  }
}
