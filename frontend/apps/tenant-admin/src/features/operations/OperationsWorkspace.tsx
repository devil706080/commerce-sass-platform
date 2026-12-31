"use client";

import { useEffect, useState } from "react";
import { PrescriptionQueue, reviewRequest } from "@/features/prescriptions/PrescriptionQueue";
import { Icon } from "@/components/Icon";
import { CategoriesWorkspace } from "@/features/catalogue/CategoriesWorkspace";
import { ProductsWorkspace } from "@/features/catalogue/ProductsWorkspace";
import { CustomersWorkspace } from "@/features/customers/CustomersWorkspace";
import { DashboardWorkspace } from "@/features/dashboard/DashboardWorkspace";
import { InventoryWorkspace } from "@/features/inventory/InventoryWorkspace";
import { RefundsWorkspace } from "@/features/orders/RefundsWorkspace";
import { OrdersWorkspace } from "@/features/orders/OrdersWorkspace";
import { useTenantBrand } from "@/features/tenant/TenantBrandProvider";
import { NotificationBell } from "@commerce-saas/ui/NotificationBell";
import { getAccessToken, getKeycloak } from "@/lib/keycloak";

type View = "dashboard" | "products" | "categories" | "inventory" | "customers" | "orders" | "refunds" | "prescriptions";
const navigation: { id: View; label: string; icon: "chart" | "box" | "tag" | "money" | "grid" | "user" }[] = [
  { id: "dashboard", label: "Dashboard", icon: "chart" },
  { id: "products", label: "Products", icon: "box" },
  { id: "categories", label: "Categories", icon: "tag" },
  { id: "inventory", label: "Inventory", icon: "grid" },
  { id: "orders", label: "Orders", icon: "money" },
  { id: "refunds", label: "Refunds", icon: "money" },
  { id: "prescriptions", label: "Prescriptions", icon: "grid" },
  { id: "customers", label: "Customers", icon: "user" },
];

export function OperationsWorkspace() {
  const brand = useTenantBrand();
  const [view, changeView] = useState<View>("dashboard");
  const [selectedOrder, setSelectedOrder] = useState("");
  function setView(next: View) {
    setSelectedOrder("");
    changeView(next);
  }
  const [canReview, setCanReview] = useState(false);
  useEffect(() => {
    let active = true;
    async function check() {
      const allowed = await reviewRequest().then(r => r.ok).catch(() => false);
      if (!active) return;
      setCanReview(allowed);
      if (!allowed) changeView(current => current === "prescriptions" ? "dashboard" : current);
    }
    void check();
    window.addEventListener("focus", check);
    return () => { active = false; window.removeEventListener("focus", check); };
  }, []);
  const titles: Record<View, [string, string]> = {
    dashboard: ["Business overview", "Real catalogue and stock information for today."],
    products: ["Products", "Create products and prepare them for sale in one workflow."],
    categories: ["Categories", "Organise products into customer-friendly storefront collections."],
    prescriptions: ["Prescriptions", "Review customer submissions for this store."],
    customers: ["Customers", "Register and view customers for this storefront."],
    inventory: ["Inventory", "Add stock, review availability and manage expiry exceptions."],
    refunds: ["Refunds", "Review cash-on-delivery returns and record manual payouts."],
    orders: ["Orders", "Manage deliveries and record cash collection."],
  };

  return <div className="admin-shell">
    <aside className="admin-sidebar">
      <div className="sidebar-brand"><span className="admin-mark">{brand.fallbackInitials}</span><div><strong>{brand.displayName}</strong><small>Commerce operations</small></div></div>
      <nav>{navigation.filter(item => item.id !== "prescriptions" || canReview).map((item) => <button className={view === item.id ? "active" : ""} key={item.id} onClick={() => setView(item.id)} type="button"><Icon name={item.icon} />{item.label}</button>)}</nav>
      <div className="sidebar-footer"><span><Icon name="user" /> Authorised tenant staff</span><button onClick={() => void getKeycloak().logout({ redirectUri: window.location.origin })} type="button"><Icon name="logout" /> Sign out</button></div>
    </aside>
    <main className="admin-main">
      <header className="admin-header"><div><p className="eyebrow">TENANT OPERATIONS</p><h1>{titles[view][0]}</h1><p>{titles[view][1]}</p></div>
        <NotificationBell endpoint="/api/tenant/notifications/api/v1/inbox/tenant_admin" accessToken={getAccessToken}
          productsEndpoint="/api/tenant/orders/api/v1/admin/orders/notification-products"
          onOrder={id => {
            setSelectedOrder(id);
            changeView("orders");
            window.scrollTo(0, 0);
          }}/>
      </header>
      {view === "dashboard" && <DashboardWorkspace onNavigate={setView} />}
      {view === "products" && <ProductsWorkspace onOpenInventory={() => setView("inventory")} />}
      {view === "categories" && <CategoriesWorkspace />}
      {view === "inventory" && <InventoryWorkspace />}
      {view === "prescriptions" && canReview && <PrescriptionQueue />}
      {view === "customers" && <CustomersWorkspace />}
      {view === "refunds" && <RefundsWorkspace />}
      {view === "orders" && <OrdersWorkspace key={selectedOrder} orderId={selectedOrder} onBack={() => setView("orders")} />}
    </main>
  </div>;
}
