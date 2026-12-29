import { NextRequest, NextResponse } from "next/server";
import { requireCustomer } from "@/lib/require-customer";
import { postalLocations } from "@/lib/postal";

const headers = { "Cache-Control": "private, no-store" };
const requests = new Map<string, number>();
let windowEnd = 0;
let pending = 0;

export async function GET(request: NextRequest, context: { params: Promise<{ pin: string }> }) {
  const { pin } = await context.params;
  const fail = (status: number) => NextResponse.json({ locations: [] }, { status, headers });
  if (!/^[1-9][0-9]{5}$/.test(pin)) return fail(400);
  const access = await requireCustomer(request);
  if (access instanceof Response) return access;

  // Bound outbound work per instance. Never retain PINs or provider results.
  if (Date.now() >= windowEnd) {
    requests.clear();
    windowEnd = Date.now() + 60_000;
  }
  const count = requests.get(access.customer) ?? 0;
  if (count >= 30 || pending >= 32 || (!count && requests.size >= 10_000)) return fail(429);
  requests.set(access.customer, count + 1);
  pending++;
  try {
    const locations = await postalLocations(pin);
    return locations.length ? NextResponse.json({ locations }, { headers }) : fail(404);
  } catch {
    return fail(503);
  } finally {
    pending--;
  }
}
