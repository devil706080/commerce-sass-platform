import { useState } from "react";
import type { Category, ProductDetails } from "@/lib/catalogue";

const medicineForms = [
  "Tablet", "Capsule", "Syrup", "Oral suspension", "Oral solution", "Injection",
  "Cream", "Ointment", "Gel", "Lotion", "Eye drops", "Ear drops", "Nasal drops",
  "Nasal spray", "Inhaler", "Powder", "Granules", "Suppository", "Transdermal patch",
  "Effervescent tablet",
];

export function pharmacyValues(data: FormData) {
  const value = (key: string) => String(data.get(key) ?? "").trim();
  const product_type: ProductDetails["product_type"] = value("product_type") === "medicine" ? "medicine" : "general";
  const medicine = product_type === "medicine";
  const strengths = data.getAll("strength");
  return {
    category_id: value("category_id"),
    product_type,
    manufacturer: value("manufacturer"),
    pack_size: value("pack_size"),
    prescription_required: medicine && data.has("prescription_required"),
    dosage_form: medicine ? value("dosage_form") : null,
    ingredients: medicine ? data.getAll("ingredient").map((name, index) => ({
      name: String(name).trim(), strength: String(strengths[index]).trim(),
    })) : [],
    delivery_days: value("delivery_days") ? Number(value("delivery_days")) : null,
    recommendation_url: value("recommendation_url") || null,
  };
}

type Props = {
  categories: Category[];
  categoryId?: string;
  onCategory?: (id: string) => void;
  product?: ProductDetails;
};

export function PharmacyFields({ product, categories, categoryId, onCategory }: Props) {
  const initialForm = product?.dosage_form ?? "";
  const [form, setForm] = useState(initialForm && !medicineForms.includes(initialForm) ? "other" : initialForm);
  const [medicine, setMedicine] = useState(product?.product_type === "medicine");
  const initial = product?.ingredients?.length ? product.ingredients :
    [{ name: product?.composition ?? "", strength: product?.strength ?? "" }];
  const [rows, setRows] = useState(() => initial.map((item, index) => ({ ...item, key: String(index) })));

  return <div className="product-fields wide full-width">
    <div className="entry-grid">
      <label>Product type
        <select required name="product_type" value={medicine ? "medicine" : "general"}
          onChange={e => setMedicine(e.target.value === "medicine")}>
          <option value="general">General product</option><option value="medicine">Medicine</option>
        </select>
      </label>
      <label>Category
        <select required name="category_id" defaultValue={categoryId ?? ""} onChange={e => onCategory?.(e.target.value)}>
          <option value="" disabled>{categories.length ? "Choose one category" : "Create a category first"}</option>
          {categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}
        </select>
      </label>
      <label>Manufacturer<input name="manufacturer" required pattern=".*\S.*" maxLength={160}
        placeholder="Company on the label" defaultValue={product?.manufacturer ?? ""} /></label>
      <label>Pack size<input name="pack_size" required pattern=".*\S.*" maxLength={100}
        placeholder={medicine ? "10 tablets or 60 mL bottle" : "1 piece or pack of 2"} defaultValue={product?.pack_size ?? ""} /></label>
    </div>
    <fieldset hidden={!medicine} disabled={!medicine} className="ingredient-group">
      <legend>Medicine details</legend>
      <label>Medicine form
        <select required name={form === "other" ? undefined : "dosage_form"} value={form} onChange={e => setForm(e.target.value)}>
          <option value="">Choose a form</option>
          {medicineForms.map(option => <option key={option}>{option}</option>)}
          <option value="other">Other</option>
        </select>
      </label>
      {form === "other" && <label>Other medicine form<input name="dosage_form" required pattern=".*\S.*"
        maxLength={100} defaultValue={medicineForms.includes(initialForm) ? "" : initialForm} /></label>}
      <p>Copy each active ingredient and its strength from the label. Include the unit or concentration.</p>
      {rows.map((item, index) => <div className="ingredient-row" key={item.key}>
        <label>Active ingredient {index + 1}<input required pattern=".*\S.*" name="ingredient" maxLength={100}
          defaultValue={item.name} placeholder="Ingredient name" /></label>
        <label>Strength<input required name="strength" maxLength={100} defaultValue={item.strength}
          pattern="(?=.*[1-9])(?=.*[A-Za-z%]).+" title="Include an amount and a unit, e.g. 1% w/w"
          placeholder="500 mg, 125 mg/5 mL or 1% w/w" /></label>
        {rows.length > 1 && <button type="button" className="table-action" aria-label={`Remove ingredient ${index+1}`}
          onClick={() => setRows(rows.filter(row => row.key !== item.key))}>Remove</button>}
      </div>)}
      {rows.length < 32 && <button type="button" className="table-action" onClick={() =>
        setRows([...rows, { key: crypto.randomUUID(), name: "", strength: "" }])}>+ Add ingredient</button>}
      <label className="batch-check"><input name="prescription_required" type="checkbox"
        defaultChecked={product?.prescription_required} /> Prescription required (draft only)</label>
    </fieldset>
    <details>
      <summary>Delivery estimate and recommendation (optional)</summary>
      <div className="entry-grid">
        <label>Estimated delivery in days<input name="delivery_days" type="number" min="1" max="365"
          defaultValue={product?.delivery_days ?? ""} /></label>
        <label>Doctor recommendation link<input name="recommendation_url" type="url" maxLength={2048}
          pattern="https://.+" placeholder="https://" defaultValue={product?.recommendation_url ?? ""} /></label>
      </div>
      <small>Only add a public recommendation that applies to this product. Customers can open this link.</small>
    </details>
  </div>;
}
