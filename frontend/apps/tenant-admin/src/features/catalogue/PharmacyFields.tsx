import type { ProductDetails } from "@/lib/catalogue";

const fields = [
  ["manufacturer", "Manufacturer", 160],
  ["strength", "Strength", 100],
  ["dosage_form", "Dosage form", 100],
  ["pack_size", "Pack size", 100],
  ["composition", "Composition / active ingredients", 500],
] as const;

export function pharmacyValues(data: FormData): ProductDetails {
  const values: ProductDetails = { prescription_required: data.has("prescription_required") };
  for (const [key] of fields) values[key] = String(data.get(key) ?? "").trim() || null;
  return values;
}

export function PharmacyFields({ product }: { product?: ProductDetails }) {
  return <details className="full-width" open={Boolean(product?.prescription_required)}>
    <summary>Pharmacy details (optional)</summary>
    <div className="admin-form">
      {fields.map(([key, label, limit]) => <label key={key} className={key === "composition" ? "full-width" : ""}>
        {label}<input name={key} maxLength={limit} defaultValue={product?.[key] ?? ""} />
      </label>)}
      <label className="full-width publish-toggle">
        <input name="prescription_required" type="checkbox" defaultChecked={product?.prescription_required} />
        Prescription required (draft only)
      </label>
    </div>
  </details>;
}
