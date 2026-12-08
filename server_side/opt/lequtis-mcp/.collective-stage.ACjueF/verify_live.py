import asyncio,json,urllib.request
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
async def check():
 async with streamablehttp_client("http://127.0.0.1:8765/mcp",timeout=10) as (r,w,_):
  async with ClientSession(r,w) as session:
   await session.initialize()
   names={x.name for x in (await session.list_tools()).tools}
   assert {"lequtis_status","lequtis_verify","lequtis_search","lequtis_collective_inventory","lequtis_collective_route"}<=names
   print("MCP tool discovery: PASS")
   res=await session.call_tool("lequtis_collective_route",{"goal":"ET architecture: recover and connect capability integration, build and verify"})
   assert not res.isError
   plan=json.loads(res.content[0].text)
   roles={x["role"] for x in plan["selected"]}
   assert {"LeQutis","Oracle","Borg Queen","Plugin Master","Hermes","Verifier","Sentinel Doc"}<=roles
   assert not plan["execution_authorized"]
   print("Live MCP routing: PASS",sorted(roles))
   res=await session.call_tool("lequtis_collective_inventory",{})
   assert not res.isError
   inv=json.loads(res.content[0].text)
   assert inv["database"]["status"]=="readable"
   print("Live MCP inventory: PASS",inv["database"])
   with urllib.request.urlopen("http://127.0.0.1:8780/api/collective",timeout=30) as resp:
    app=json.load(resp)
   assert app["roles"]==inv["roles"]
   assert app["database"]["status"]=="readable"
   with urllib.request.urlopen("http://127.0.0.1:8780/api/status",timeout=10) as resp:
    assert resp.status==200
   print("Live PWA collective + existing status: PASS")
asyncio.run(check())

