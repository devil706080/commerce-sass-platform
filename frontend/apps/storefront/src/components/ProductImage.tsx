"use client";

import { useState, useCallback } from "react";
import { categoryIcon, icons } from "../../../../packages/ui/category-icons";
import { Icon } from "./Icon";

export function ProductImage({ id, name, eager = false, medicine }: { id: string; name: string; eager?: boolean; medicine?: boolean }) {
  const [loaded, setLoaded] = useState("");
  const [failed, setFailed] = useState("");
  const checkImage = useCallback((image: HTMLImageElement | null) => {
    if (!image?.complete) return;
    if (image.naturalWidth) setLoaded(id);
    else setFailed(id);
  }, [id]);
  return <div className="product-image">
    {failed === id && medicine !== undefined
      ? <div className="illustrated-product" role="img" aria-label={`Illustration only. No photo for ${name}.`}>
          <img alt="" src={medicine ? icons.bag.src : categoryIcon(name).src} />
          <small>Illustration</small>
        </div>
      : loaded !== id && <div aria-hidden="true" className="product-image-placeholder"><Icon name="bag" /></div>}
    {failed !== id && <img ref={checkImage} key={id} style={{ opacity: loaded === id ? 1 : 0 }}
      onLoad={() => setLoaded(id)} src={`/api/products/${encodeURIComponent(id)}/image`} alt={name}
      loading={eager ? "eager" : "lazy"} decoding="async" onError={() => setFailed(id)} />}
  </div>;
}
