import { useEffect, useState } from "react";
import { catalogueApi } from "@/lib/catalogue";
import styles from "./returns.module.css";

type Props = {
  line: { product_id: string; sku: string };
  disabled: boolean;
  submit: (disposition: string) => void;
};

export function InspectionForm({ line, disabled, submit }: Props) {
  const [verified, setVerified] = useState<boolean>();
  const { sku } = line;
  useEffect(() => {
    let active = true;
    catalogueApi.product(line.product_id).then(product => {
        if (active) setVerified(Boolean(product.id === line.product_id && product.sku === sku &&
          product.product_type === "general" && product.prescription_required === false &&
          product.manufacturer?.trim() && product.pack_size?.trim()));
      }).catch(() => { if (active) setVerified(false); });
    return () => { active = false; };
  }, [line.product_id, sku]);

  return <form onSubmit={event => {
      event.preventDefault();
      submit(String(new FormData(event.currentTarget).get("disposition")));
    }}>
      <fieldset className={styles.choices}>
        <legend>What condition are the returned items in?</legend>
        <label><input type="radio" name="disposition" value="HOLD" required/>
          <span><strong>Keep out of stock</strong><small>Medicines, damaged or unverified items</small></span></label>
        <label><input type="radio" name="disposition" value="RESTOCK" disabled={!verified} required/>
          <span><strong>Suitable for resale</strong><small>{verified ? "All units are intact and verified" :
            verified === false ? "Only verified general products qualify" : "Checking product details..."}</small></span></label>
      </fieldset>
      <button disabled={disabled}>Save inspection</button>
    </form>;
}
