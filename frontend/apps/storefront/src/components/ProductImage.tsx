"use client";

import { useState, useCallback } from "react";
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
    <div aria-hidden="true" className="product-image-placeholder">{medicine === undefined ? <Icon name="bag" /> :
      medicine ? <span>&#x1F48A;</span> : <svg viewBox="0 0 56 56" fill="none" aria-hidden="true">
        <path fill="currentColor" d="M28 4 51 16 28 28 5 16z" opacity=".55"/>
        <path fill="currentColor" d="M5 19 26 30v23L5 41z" opacity=".75"/>
        <path fill="currentColor" d="M51 19 30 30v23l21-12z"/>
        <path stroke="white" strokeWidth="5" d="m17 9 23 12v11" opacity=".9"/>
      </svg>}</div>
    {failed !== id && <img ref={checkImage} key={id} style={{ opacity: loaded === id ? 1 : 0 }}
      onLoad={() => setLoaded(id)} src={`/api/products/${encodeURIComponent(id)}/image`} alt={name}
      loading={eager ? "eager" : "lazy"} decoding="async" onError={() => setFailed(id)} />}
  </div>;
}
