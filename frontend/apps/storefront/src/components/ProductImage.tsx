"use client";

import { useState } from "react";
import { Icon } from "./Icon";

export function ProductImage({ id, name, eager = false }: { id: string; name: string; eager?: boolean }) {
  const [failed, setFailed] = useState(false);
  return <div className="product-image">
    <div aria-hidden="true" className="product-image-placeholder"><Icon name="bag" /></div>
    {!failed && <img src={`/api/products/${encodeURIComponent(id)}/image`} alt={name}
      loading={eager ? "eager" : "lazy"} decoding="async" onError={() => setFailed(true)} />}
  </div>;
}
