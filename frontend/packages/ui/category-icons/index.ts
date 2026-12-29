import aid from "./aid.webp";
import bag from "./bag.webp";
import bear from "./bear.webp";
import bottles from "./bottles.webp";
import brush from "./brush.webp";
import care from "./care.webp";
import cream from "./cream.webp";
import device from "./device.webp";
import feeding from "./feeding.webp";
import gauze from "./gauze.webp";
import heat from "./heat.webp";
import herbal from "./herbal.webp";
import hygiene from "./hygiene.webp";
import mask from "./mask.webp";
import medicine from "./medicine.webp";
import oral from "./oral.webp";
import skin from "./skin.webp";
import soap from "./soap.webp";
import socks from "./socks.webp";
import tablets from "./tablets.webp";
import tissue from "./tissue.webp";
import towel from "./towel.webp";
import vitamins from "./vitamins.webp";

import { illustration } from "./illustration";

export const icons = {
  aid: { label: "First aid", src: aid.src },
  bag: { label: "Pharmacy", src: bag.src },
  bear: { label: "Baby care", src: bear.src },
  bottles: { label: "Liquids", src: bottles.src },
  brush: { label: "Toothbrush", src: brush.src },
  care: { label: "Family care", src: care.src },
  cream: { label: "Cream", src: cream.src },
  device: { label: "Devices", src: device.src },
  feeding: { label: "Feeding", src: feeding.src },
  gauze: { label: "Dressings", src: gauze.src },
  heat: { label: "Heat therapy", src: heat.src },
  herbal: { label: "Herbal", src: herbal.src },
  hygiene: { label: "Personal care", src: hygiene.src },
  mask: { label: "Eye care", src: mask.src },
  medicine: { label: "Medicine", src: medicine.src },
  oral: { label: "Oral care", src: oral.src },
  skin: { label: "Skin care", src: skin.src },
  soap: { label: "Soap", src: soap.src },
  socks: { label: "Foot care", src: socks.src },
  tablets: { label: "Tablets", src: tablets.src },
  tissue: { label: "Tissues", src: tissue.src },
  towel: { label: "Towels", src: towel.src },
  vitamins: { label: "Vitamins", src: vitamins.src },
} as const;

export function categoryIcon(slug: string, key?: string | null) {
  return key && Object.hasOwn(icons, key) ? icons[key as keyof typeof icons] : icons[illustration(slug)];
}
