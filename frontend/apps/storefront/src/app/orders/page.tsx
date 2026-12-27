import Link from "next/link";
import { OrderHistory } from "@/components/OrderHistory";

export default async function OrdersPage({ searchParams }: {
  searchParams: Promise<{ order_id?: string; cursor?: string; q?: string; days?: string; unshipped?: string }>
}) {
  const { order_id, cursor, q, days, unshipped } = await searchParams;
  const listParams = new URLSearchParams();
  for (const [key,value] of Object.entries({ cursor, q, days, unshipped })) {
    if (value) listParams.set(key,value);
  }
  const listUrl = "/orders?" + listParams.toString();
  return <section className="shell shop-page orders-page">
    <h1 className="page-title">{order_id ? "Order details" : "My orders"}</h1>
    {order_id && <Link href={listUrl}>Back to my orders</Link>}
    {!order_id && <form className="order-filters" action="/orders">
      <input type="search" aria-label="Search orders" name="q" defaultValue={q} maxLength={100} placeholder="Product name or order number"/>
      <select aria-label="Order period" name="days" defaultValue={days || "0"}><option value="0">All dates</option><option value="90">Past 90 days</option><option value="365">Past year</option></select>
      <label><input type="checkbox" name="unshipped" value="true" defaultChecked={unshipped==="true"}/> Not yet shipped</label>
      <button>Search orders</button></form>}
    <OrderHistory filters={new URLSearchParams({q:q||"", days:days||"0", unshipped:unshipped==="true"?"true":"false"}).toString()} key={JSON.stringify([order_id,cursor,q,days,unshipped])} orderId={order_id} cursor={cursor} />
  </section>;
}
