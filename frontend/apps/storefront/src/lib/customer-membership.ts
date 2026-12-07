export async function customerMembership(token: string): Promise<boolean> {
  const response = await fetch("/api/v1/customers/me", {
    headers: { Authorization: `Bearer ${token}` }, cache: "no-store",
  });
  if (response.status === 401 || response.status === 403) return false;
  if (!response.ok) throw new Error("Customer access is temporarily unavailable");
  return (await response.json()).registered === true;
}
