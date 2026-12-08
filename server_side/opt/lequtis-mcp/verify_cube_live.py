import asyncio,json,sys,hashlib
from datetime import datetime,timezone
from mcp.client.streamable_http import streamablehttp_client
from mcp import ClientSession
async def main():
 port=int(sys.argv[1]) if len(sys.argv)>1 else 8765
 async with streamablehttp_client(f"http://127.0.0.1:{port}/mcp") as (r,w,_):
  async with ClientSession(r,w) as s:
   await s.initialize()
   tools={x.name for x in (await s.list_tools()).tools}
   required={"lequtis_status","lequtis_verify","lequtis_search","lequtis_collective_inventory","lequtis_collective_route","lequtis_cube_inventory","lequtis_cube_plan"}
   checks={"existing_and_new_tools":required.issubset(tools)}
   async def call(name,args={}):
    result=await s.call_tool(name,args)
    assert not result.isError, name
    return json.loads(result.content[0].text)
   status=await call("lequtis_status")
   checks["status_read"]=status["kernel"]["exit"]==0
   verify=await call("lequtis_verify")
   checks["independent_chain"]=verify["exit"]==0 and verify["result"]["ok"] is True
   inv=await call("lequtis_cube_inventory")
   checks["inventory"]=inv["schema"]=="lequtis.cube.inventory.v1" and len(inv["components"]["models"])>=8
   direct=await call("lequtis_cube_plan",{"goal":"show canonical status"})
   checks["verified_direct_route"]=direct["status"]=="qualified_proposal" and direct["selected"]["model"] is None and direct["selected"]["tools"]==["lequtis_status"]
   chain=await call("lequtis_cube_plan",{"goal":"verify canonical event chain"})
   checks["verified_chain_route"]=chain["status"]=="qualified_proposal" and chain["selected"]["tools"]==["lequtis_verify"]
   failed=await call("lequtis_cube_plan",{"goal":"short text"})
   checks["failed_model_excluded"]=failed["status"]=="blocked" and failed["selected"] is None
   private=await call("lequtis_cube_plan",{"goal":"research recent models","private_only":True})
   checks["no_unverified_or_paid_route"]=private["selected"] is None and private["budget_eur"]==0
   ordinary=await call("lequtis_collective_route",{"goal":"show canonical status"})
   checks["existing_router_integration"]=ordinary["schema"]=="lequtis.collective.route.v1" and ordinary["cube"]["status"]=="qualified_proposal"
   checks["authority_boundary"]=all(x["execution_authorized"] is False for x in (direct,chain,failed,private)) and ordinary["execution_authorized"] is False
   receipt={"utc":datetime.now(timezone.utc).isoformat(),"port":port,"checks":checks,"passed":sum(checks.values()),"total":len(checks),"tools":sorted(tools)}
   print(json.dumps(receipt))
   assert all(checks.values()),receipt
asyncio.run(main())
