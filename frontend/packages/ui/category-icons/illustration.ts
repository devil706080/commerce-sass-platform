// Decorative artwork only. Never use these hints for category assignment or medical data.
export function illustration(label: string) {
  const slug = label.toLowerCase().replace(/[^a-z0-9]+/g, "-");
  if (/towel/.test(slug)) return "towel";
  if (/gauze|bandage/.test(slug)) return "gauze";
  if (/toothbrush/.test(slug)) return "brush";
  if (/soap/.test(slug)) return "soap";
  if (/eye|sleep-mask/.test(slug)) return "mask";
  if (/socks|foot/.test(slug)) return "socks";
  if (/tissue/.test(slug)) return "tissue";
  if (/hot-water|heat-pad/.test(slug)) return "heat";
  if (/tablet/.test(slug)) return "tablets";
  if (/syrup|droplet|liquid/.test(slug)) return "bottles";
  if (/cream/.test(slug)) return "cream";
  if (/baby-care|kids|child/.test(slug)) return "bear";
  if (/oral|dental|tooth/.test(slug)) return "oral";
  if (/first-aid|wound|emergency/.test(slug)) return "aid";
  if (/skin|beauty/.test(slug)) return "skin";
  if (/hygiene|personal|bath|hair/.test(slug)) return "hygiene";
  if (/baby|infant|feeding/.test(slug)) return "feeding";
  if (/herb|natural|ayurved/.test(slug)) return "herbal";
  if (/vitamin|supplement|nutrition/.test(slug)) return "vitamins";
  if (/medicine|capsule/.test(slug)) return "medicine";
  if (/device|thermometer|equipment/.test(slug)) return "device";
  if (/health|care/.test(slug)) return "care";
  if (/wellness/.test(slug)) return "herbal";
  return "bag";
}

