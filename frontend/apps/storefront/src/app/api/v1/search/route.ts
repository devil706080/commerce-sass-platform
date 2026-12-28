import { discover, validQuery } from "@/lib/search";

export async function GET(request: Request) {
  const params = new URL(request.url).searchParams;
  const q = params.get("q")?.trim() ?? "";
  const headers = { "Cache-Control": "private, no-store" };
  const category = params.get("category") ?? undefined;
  if (!validQuery(q) || params.size !== (category === undefined ? 1 : 2) ||
      (category !== undefined && (category.length > 160 || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(category)))) {
    return Response.json([], { status: 400, headers });
  }
  try {
    const { products } = await discover({ q, category }, true);
    return Response.json(products.map(({ id, name, manufacturer, pack_size }) =>
      ({ id, name, manufacturer, pack_size })), { headers });
  } catch {
    return Response.json([], { status: 503, headers });
  }
}
