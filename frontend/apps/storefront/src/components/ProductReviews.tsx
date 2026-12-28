import Link from "next/link";
import { checkoutTenantContext } from "@/lib/tenant";

type Reviews = {count:number;average:number|null;more:boolean;items:{rating:number;message:string;created_at:string}[]};

type Query = Record<string, string | undefined>;

function reviewParams(query: Query) {
  const params = new URLSearchParams();
  for (const key of ["rating", "sort", "since", "offset"]) {
    const value = query[key];
    if (typeof value === "string" && value) params.set(key, value);
  }
  return params;
}

export async function getProductReviews(productId: string, query: Query): Promise<Reviews | null> {
  try {
    const url = new URL("/api/v1/products/" + productId + "/reviews", process.env.CHECKOUT_API_INTERNAL_URL);
    url.search = reviewParams(query).toString();
    const response = await fetch(url, {
      cache: "no-store", signal: AbortSignal.timeout(6000),
      headers: { "X-Tenant-Context": await checkoutTenantContext() },
    });
    return response.ok ? await response.json() : null;
  } catch { return null; }
}

export function ProductReviews({ data, query }: { data: Reviews | null; query: Query }) {
  if (!data) return <section id="reviews" className="product-reviews"><h2>Customer reviews</h2><p>Reviews are temporarily unavailable.</p></section>;
  const params = reviewParams(query);
  if (query.fromOrders !== undefined) params.set("fromOrders",query.fromOrders);
  params.set("offset",String(Number(query.offset||0)+20));
  return <section className="product-reviews" id="reviews"><h2>Customer reviews</h2>
    {data.count ? <p><strong>{data.average} out of 5</strong> from {data.count} verified purchase {data.count===1?"review":"reviews"}</p>
    : <p>No rated product reviews yet.</p>}
    {data.count>0 && <form action="#reviews">{query.fromOrders !== undefined && <input type="hidden" name="fromOrders" value={query.fromOrders}/>}
      <label>Rating<select name="rating" defaultValue={query.rating||""}><option value="">All ratings</option>{[5,4,3,2,1].map(n=><option key={n} value={n}>{n} stars</option>)}</select></label>
      <label>From date<input type="date" name="since" defaultValue={query.since}/></label>
      <label>Sort by<select name="sort" defaultValue={query.sort||"recent"}><option value="recent">Newest first</option><option value="oldest">Oldest first</option><option value="highest">Highest rated</option><option value="lowest">Lowest rated</option></select></label><button>Apply</button></form>}
    {data.count>0 && !data.items.length && <p>No reviews match these filters.</p>}
    {data.items.map((item,i)=><article key={item.created_at+i}><strong aria-label={item.rating+" out of 5 stars"}>{"\u2605".repeat(item.rating)+"\u2606".repeat(5-item.rating)}</strong>
      <p>Verified purchase &middot; <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleDateString()}</time></p><p>{item.message}</p></article>)}
    {data.more && <Link href={`?${params}#reviews`}>More reviews</Link>}
  </section>;
}
