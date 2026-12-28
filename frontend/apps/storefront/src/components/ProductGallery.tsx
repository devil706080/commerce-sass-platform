"use client";

import { useRef, useState, type ReactNode } from "react";
import { ProductImage } from "./ProductImage";

type Props = {
  id: string;
  name: string;
  photos: { id: string; alt: string }[];
  medicine: boolean;
  children: ReactNode;
};

export function ProductGallery({ id, name, photos, medicine, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [selected, setSelected] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const [zoom, setZoom] = useState(false);
  const [failed, setFailed] = useState<string[]>([]);
  const images = photos.filter(photo => !failed.includes(photo.id));
  const index = Math.min(selected, images.length - 1);
  const current = images[index];
  const url = (photo: string) => `/api/products/${id}/image?image=${photo}`;

  function show(position: number) {
    setZoom(false);
    setSelected((position + images.length) % images.length);
  }

  function skip(photo: string) {
    setFailed(previous => previous.includes(photo) ? previous : [...previous, photo]);
    setZoom(false);
  }

  return <section className="product-gallery" aria-label="Product photos" onKeyDown={event => {
    if (images.length < 2) return;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      show(index + (event.key === "ArrowRight" ? 1 : -1));
    }
  }}>
    <div className="product-detail-art">
      {current ? <button type="button" className="gallery-open" aria-label="Enlarge product photo"
        onClick={() => { setExpanded(true); dialog.current?.showModal(); }}>
        <img key={current.id} src={url(current.id)} alt={current.alt} onError={() => skip(current.id)} />
        <span>Zoom</span>
      </button> : <ProductImage id={id} name={name} medicine={medicine} eager />}
      {children}
    </div>
    {images.length > 1 && <div className="gallery-strip">
      {images.map((photo, i) => <button type="button" key={photo.id} aria-pressed={index === i}
        aria-label={`Show photo ${i + 1} of ${images.length}`} onClick={() => show(i)}>
        <img src={url(photo.id)} alt="" loading="lazy" onError={() => skip(photo.id)} />
      </button>)}
    </div>}
    {current && <dialog ref={dialog} className="gallery-dialog" aria-label={name}
      onClose={() => { setExpanded(false); setZoom(false); }}>
      <div className="gallery-tools">
        <span aria-live="polite">{index + 1} / {images.length}</span>
        {images.length > 1 && <>
          <button type="button" aria-label="Previous photo" onClick={() => show(index - 1)}>&larr;</button>
          <button type="button" aria-label="Next photo" onClick={() => show(index + 1)}>&rarr;</button>
        </>}
        <button type="button" onClick={() => setZoom(!zoom)}>{zoom ? "Fit" : "2x"}</button>
        <button type="button" onClick={() => dialog.current?.close()}>Close</button>
      </div>
      {expanded && <div className="gallery-viewport" key={current.id} data-zoom={zoom}>
        <img src={url(current.id)} alt={current.alt} onError={() => skip(current.id)} />
      </div>}
    </dialog>}
  </section>;
}
