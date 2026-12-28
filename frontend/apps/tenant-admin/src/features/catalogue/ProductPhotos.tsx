import { useEffect, useState } from "react";
import { mediaDisplayUrl } from "@/lib/catalogue";
import { addPhotos, imageLimit, movePhoto, type Photo } from "./productImages";

export function PhotoPreview({ photo }: { photo: Photo }) {
  const [preview, setPreview] = useState("");
  useEffect(() => {
    if (!(photo instanceof File)) return;
    const url = URL.createObjectURL(photo);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [photo]);
  const src = photo instanceof File ? preview : mediaDisplayUrl(photo.url);
  return src ? <img src={src} alt={photo instanceof File ? photo.name : photo.alt_text ?? "Product"} /> : null;
}

type Props = { photos: Photo[]; onChange: (photos: Photo[]) => void; busy: boolean };

export function ProductPhotos({ photos, onChange, busy }: Props) {
  const [error, setError] = useState("");
  function change(next: Photo[]) {
    setError("");
    onChange(next);
  }
  return <fieldset className="wide photo-manager" disabled={busy}>
    <legend>Product images <span>{photos.length} / {imageLimit}</span></legend>
    <small>The first image appears on product cards. JPEG, PNG or WebP, up to 5 MB each.</small>
    <div className="photo-list">
      {photos.map((photo, index) => {
        const key = photo instanceof File ? JSON.stringify([photo.name, photo.size, photo.lastModified]) : photo.id;
        return <div className="photo-tile" key={key} role="group" aria-label={`Image ${index + 1}`}>
          <PhotoPreview photo={photo} />
          <button type="button" className="photo-primary" aria-pressed={index === 0}
            disabled={!index} onClick={() => change(movePhoto(photos, index, 0))}>
            {index === 0 ? "Primary" : "Make primary"}
          </button>
          <div className="photo-controls">
            <button type="button" disabled={!index} aria-label="Move earlier"
              onClick={() => change(movePhoto(photos, index, index - 1))}>&larr;</button>
            <button type="button" disabled={index === photos.length - 1} aria-label="Move later"
              onClick={() => change(movePhoto(photos, index, index + 1))}>&rarr;</button>
            <button type="button" aria-label="Remove image"
              onClick={() => change(photos.filter(item => item !== photo))}>&times;</button>
          </div>
        </div>;
      })}
      {photos.length < imageLimit && <label className="photo-add">
        <span aria-hidden="true">+</span>Add images
        <input type="file" multiple accept="image/jpeg,image/png,image/webp" onChange={event => {
          const files = Array.from(event.target.files ?? []);
          event.target.value = "";
          try { change(addPhotos(photos, files)); }
          catch (cause) { setError(cause instanceof Error ? cause.message : "Check the selected files."); }
        }} />
      </label>}
    </div>
    {error && <p role="alert">{error}</p>}
  </fieldset>;
}
