export const provisioningServiceKeys = [
  "identity_access",
  "catalogue_fixture",
  "inventory_fixture",
  "media_fixture",
  "pricing",
] as const;

export type ProvisioningServiceKey = (typeof provisioningServiceKeys)[number];

export const defaultProvisioningServices: ProvisioningServiceKey[] = [
  ...provisioningServiceKeys,
];

export const servicePresentation: Record<
  ProvisioningServiceKey,
  { name: string; description: string }
> = {
  identity_access: {
    name: "Identity & Access",
    description: "Tenant owner and staff memberships",
  },
  catalogue_fixture: {
    name: "Catalogue",
    description: "Products, categories and variants",
  },
  inventory_fixture: {
    name: "Inventory",
    description: "Stock, batches and availability",
  },
  media_fixture: {
    name: "Media",
    description: "Secure product image storage",
  },
  pricing: {
    name: "Pricing & Promotions",
    description: "MRP, selling prices, savings and secure quotes",
  },
};

export function provisioningServiceName(serviceKey: string): string {
  return servicePresentation[serviceKey as ProvisioningServiceKey]?.name ?? serviceKey;
}

export function canRequestProvisioning(status: string): boolean {
  return status === "PENDING" || status === "PROVISIONING" || status === "ACTIVE";
}
