import { NextRequest, NextResponse } from "next/server";
import { requireCustomer } from "@/lib/require-customer";

export async function GET(request: NextRequest) {
  const access = await requireCustomer(request);
  if (access instanceof Response) return access;
  return NextResponse.json({ registered: true }, { headers: { "Cache-Control": "private, no-store" } });
}
