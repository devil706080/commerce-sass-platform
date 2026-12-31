import { NextRequest, NextResponse } from "next/server";
import { requireCustomer } from "@/lib/require-customer";

export const GET = (request: NextRequest) => membership(request, false);
export const POST = (request: NextRequest) => membership(request, true);

async function membership(request: NextRequest, register: boolean) {
  const access = await requireCustomer(request, register);
  if (access instanceof Response) return access;
  return NextResponse.json({ registered: true }, { headers: { "Cache-Control": "private, no-store" } });
}
