"use client";

import { useEffect, useEffectEvent, useState } from "react";
import { customerAccessToken } from "@/lib/customer-session";
import type { Location } from "@/lib/postal";
import type { Address } from "./CheckoutDetails";

type Props = { address: Address; update: (next: Address) => void };

export function DeliveryFields({ address, update }: Props) {
  const india = address.country_code === "IN";
  const [showCountry, setShowCountry] = useState(!india);
  const [pin, setPin] = useState("");
  const [tooLong, setTooLong] = useState(false);
  const [locations, setLocations] = useState<Location[]>([]);
  const [locality, setLocality] = useState("");

  const apply = useEffectEvent((options: Location[]) => {
    if (!india || pin !== address.postal_code) return;
    const first = options[0];
    const city = options.every(o => o.city === first.city) ? first.city : "";
    const region = options.every(o => o.region === first.region) ? first.region : "";
    setLocations(options);
    // Preserve any manual entry made while waiting for the network.
    update({ ...address, city: address.city || city, region: address.region || region });
  });

  useEffect(() => {
    if (!/^[1-9][0-9]{5}$/.test(pin)) return;
    const controller = new AbortController();
    const { signal } = controller;
    const timer = setTimeout(async () => {
      try {
        const token = await customerAccessToken();
        const response = await fetch(`/api/v1/locations/IN/pincodes/${pin}`, {
          headers: { Authorization: `Bearer ${token}` }, cache: "no-store", signal,
        });
        if (signal.aborted) return;
        if (!response.ok) return;
        const { locations } = await response.json();
        if (!signal.aborted && locations?.length) apply(locations);
      } catch {
        // Suggestions are optional. Manual entry stays available.
      }
    }, 300);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [pin]);

  function streetOnly() {
    if (!locality || !address.address_line.endsWith(", " + locality)) return address.address_line;
    return address.address_line.slice(0, -locality.length - 2);
  }

  function changePostal(code: string, country = address.country_code) {
    const next = country === "IN" ? code : "";
    setPin(next);
    setLocations([]);
    setLocality("");
    setTooLong(false);
    const reset = india && address.postal_code.length === 6 && (code !== address.postal_code || country !== "IN");
    update({ ...address, country_code: country, postal_code: code,
      ...(reset ? { city: "", region: "", address_line: streetOnly() } : {}) });
  }

  function choose(index: string) {
    const option = locations[Number(index)];
    const street = streetOnly().trim();
    const name = index ? option.locality : "";
    const line = name && !street.toLowerCase().endsWith(name.toLowerCase()) ? street + ", " + name : street;
    if (line.length > 150) { setTooLong(true); return; }
    setLocality(line === street ? "" : name);
    setTooLong(false);
    update({ ...address, address_line: line, ...(index && {
      city: option.city || address.city, region: option.region,
    }) });
  }

  return <div className="checkout-fields">
    <label>Full name<input required autoComplete="name" maxLength={150} value={address.recipient}
      onChange={e => update({ ...address, recipient: e.target.value })} /></label>
    <label>Phone number (optional)<input type="tel" autoComplete="tel" maxLength={24} value={address.phone}
      onChange={e => update({ ...address, phone: e.target.value })} /></label>
    <label>{india ? "PIN code" : "Postal code"}
      <input required autoComplete="postal-code" inputMode={india ? "numeric" : "text"}
        pattern={india ? "[1-9][0-9]{5}" : undefined} maxLength={india ? 6 : 24}
        value={address.postal_code} onChange={e => changePostal(e.target.value)} />
    </label>
    {showCountry ? <label>Country code (2 letters)<input required autoComplete="country"
      maxLength={2} pattern="[A-Z]{2}" value={address.country_code}
      onChange={e => changePostal(address.postal_code, e.target.value.toUpperCase())} /></label> :
      <div className="delivery-country">India<button type="button" onClick={() => setShowCountry(true)}>Change country</button></div>}
    <label>City<input required autoComplete="address-level2" maxLength={150} value={address.city}
      onChange={e => update({ ...address, city: e.target.value })} /></label>
    <label>State or region<input required autoComplete="address-level1" maxLength={150} value={address.region}
      onChange={e => update({ ...address, region: e.target.value })} /></label>
    <label className="checkout-wide">Street address<textarea required autoComplete="street-address" rows={3}
      maxLength={150} value={address.address_line}
      onChange={e => { setLocality(""); setTooLong(false); update({ ...address, address_line: e.target.value }); }} /></label>
    {tooLong && <small className="checkout-wide" role="alert">Shorten the street address before adding a locality.</small>}
    {locations[0]?.locality && <label className="checkout-wide">Add locality to street address (optional)
      <select disabled={!address.address_line.trim()} value={locality ? String(locations.findIndex(o => o.locality === locality)) : ""}
        onChange={e => choose(e.target.value)}>
        <option value="">{address.address_line.trim() ? "Choose a locality" : "Enter your street address first"}</option>
        {locations.map((o, i) => <option key={i} value={i}>{o.locality}{o.city && o.city !== o.locality ? " - " + o.city : ""}</option>)}
      </select>
    </label>}
    {locations[0]?.source === "osm" && <small className="checkout-wide">
      <a href="https://www.openstreetmap.org/copyright" rel="noopener noreferrer" target="_blank">&copy; OpenStreetMap contributors</a>
    </small>}
  </div>;
}
