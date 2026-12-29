export type Location = { locality: string; city: string; region: string; source?: "osm" };

function text(value: unknown) {
  if (typeof value !== "string") return "";
  const name = value.trim();
  return name.length <= 150 && !/^(?:na|n\/a|not available)$/i.test(name)
    && !/[<>\x00-\x1f]/.test(name) ? name : "";
}

export async function postalLocations(pin: string): Promise<Location[]> {
  const base = process.env.INDIA_POSTAL_API_URL;
  if (!base || !/^[1-9][0-9]{5}$/.test(pin)) throw new Error("Invalid postal lookup");
  const url = endpoint(base);
  url.pathname = url.pathname.replace(/\/?$/, "/") + pin;
  const result = (await readJson(url))?.[0];
  if (result?.Status === "Error" && result.Message === "No records found" && result.PostOffice == null) {
    return fallback(pin);
  }
  if (result?.Status !== "Success" || !Array.isArray(result.PostOffice)) throw new Error("Invalid response");
  const locations: Location[] = [];
  for (const office of result.PostOffice) {
    if (office?.Pincode !== pin || office.Country !== "India") continue;
    const region = text(office.State);
    const locality = text(office.Name);
    const city = text(office.Block);
    if (region && locality) locations.push({ locality, region, city });
  }
  return locations.length ? locations.sort((a, b) => a.locality.localeCompare(b.locality)) : fallback(pin);
}

async function fallback(pin: string): Promise<Location[]> {
  const base = process.env.INDIA_POSTAL_FALLBACK_URL;
  if (!base) return [];
  const url = endpoint(base);
  url.searchParams.set("q", pin + " India");
  url.searchParams.set("limit", "12");
  const { features } = await readJson(url);
  if (!Array.isArray(features)) throw new Error("Invalid location response");
  let match: Location | undefined;
  for (const feature of features) {
    const place = feature?.properties;
    if (place?.countrycode !== "IN" || place.postcode !== pin) continue;
    const city = text(place.city);
    const region = text(place.state);
    if (!city || !region) continue;
    if (match && (match.city !== city || match.region !== region)) return [];
    match = { city, region, locality: "", source: "osm" };
  }
  return match ? [match] : [];
}

function endpoint(base: string) {
  const url = new URL(base);
  if (url.protocol !== "https:" || url.username || url.password || url.search || url.hash) {
    throw new Error("Invalid postal endpoint");
  }
  return url;
}

async function readJson(url: URL) {
  const response = await fetch(url, {
    headers: { Accept: "application/json" }, redirect: "error", credentials: "omit",
    cache: "no-store", signal: AbortSignal.timeout(4000),
  });
  if (!response.ok || !response.body || !response.headers.get("content-type")?.includes("application/json")) {
    await response.body?.cancel();
    throw new Error("Postal lookup unavailable");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let body = "";
  let bytes = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    bytes += value.byteLength;
    if (bytes > 128 * 1024) {
      await reader.cancel();
      throw new Error("Postal response too large");
    }
    body += decoder.decode(value, { stream: true });
  }
  return JSON.parse(body + decoder.decode());
}
