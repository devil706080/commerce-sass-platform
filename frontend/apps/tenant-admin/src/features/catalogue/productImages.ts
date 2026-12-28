import {
  catalogueApi, deleteUploadedImage, mediaAssetId, uploadProductImage, validateProductImage,
  type ProductImage,
} from "@/lib/catalogue";

export const imageLimit = 6;
export type Photo = File | ProductImage;

export function addPhotos(current: Photo[], files: File[]) {
  if (current.length + files.length > imageLimit) {
    throw new Error(`Choose up to ${imageLimit} images per product.`);
  }
  const seen = new Set<string>();
  for (const photo of [...current, ...files]) {
    if (!(photo instanceof File)) continue;
    validateProductImage(photo);
    const key = JSON.stringify([photo.name, photo.size, photo.lastModified]);
    if (seen.has(key)) throw new Error("This file is already selected.");
    seen.add(key);
  }
  return [...current, ...files];
}

export function movePhoto(photos: Photo[], from: number, to: number) {
  const result = [...photos];
  const [photo] = result.splice(from, 1);
  result.splice(to, 0, photo);
  return result;
}

export async function cleanImage(image: ProductImage) {
  const id = mediaAssetId(image.url);
  if (id) await deleteUploadedImage(id).catch(() => undefined);
}

export async function savePhotos(productId: string, name: string, original: ProductImage[], photos: Photo[]) {
  if (photos.length === original.length && photos.every((photo, index) => photo === original[index])) return;
  if (photos.length > imageLimit) throw new Error(`Choose up to ${imageLimit} images.`);

  const current = await catalogueApi.productImages(productId);
  if (current.length !== original.length || current.some((image, i) =>
    image.id !== original[i].id || image.sort_order !== original[i].sort_order || image.url !== original[i].url
  )) throw new Error("The gallery changed elsewhere. Reopen the product and check its images.");

  const retained = new Set<string>();
  for (const [index, photo] of photos.entries()) {
    if (photo instanceof File) {
      const asset = await uploadProductImage(photo);
      try {
        await catalogueApi.addProductImage(productId, { url: asset.url, alt_text: name, sort_order: index });
      } catch (error) {
        // A lost response can hide a committed link. Never delete its underlying file.
        const linked = await catalogueApi.productImages(productId).catch(() => null);
        if (linked && !linked.some(image => image.url === asset.url)) {
          await deleteUploadedImage(asset.id).catch(() => undefined);
        }
        throw error;
      }
    } else {
      retained.add(photo.id);
      if (photo.sort_order !== index) {
        await catalogueApi.updateProductImage(productId, photo.id, { sort_order: index });
      }
    }
  }
  // Complete all additions before removing any existing photo.
  for (const image of original) {
    if (retained.has(image.id)) continue;
    await catalogueApi.deleteProductImage(productId, image.id);
    await cleanImage(image);
  }
}
