"use client";
import { useEffect,useState } from "react";
import { getAccessToken } from "@/lib/keycloak";

export function ProductReturnPolicy({productId}:{productId:string}) {
  const [days,setDays]=useState("");
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const url="/api/tenant/orders/api/v1/admin/orders/return-policy/"+productId;
  useEffect(()=>{
    const controller=new AbortController();
    async function load(){
      const res=await fetch(url,{cache:"no-store",signal:controller.signal,headers:{Authorization:"Bearer "+await getAccessToken()}});
      if(!res.ok) throw new Error();
      setDays(String((await res.json()).return_days));
    }
    load().catch(()=>{if(!controller.signal.aborted)setNotice("Could not load return period.");});
    return ()=>controller.abort();
  },[url]);
  return <form className="admin-form" onSubmit={async e=>{
    e.preventDefault();setBusy(true);
    try{
      const res=await fetch(url,{method:"PUT",headers:{Authorization:"Bearer "+await getAccessToken(),"Content-Type":"application/json"},body:JSON.stringify({return_days:Number(days)})});
      if(!res.ok)throw new Error();
      setNotice("Saved for future deliveries.");
    }catch{setNotice("Could not save return period.");}finally{setBusy(false);}
  }}><label>Return period after delivery (days)<input type="number" min={0} max={365} required value={days} onChange={e=>setDays(e.target.value)}/></label>
  <small>Use 0 to disable returns for this product.</small><button disabled={busy||days===""}>Save return period</button><span role="status">{notice}</span></form>;
}
