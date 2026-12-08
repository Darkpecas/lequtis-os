import asyncio,json,sys
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
async def check(profile):
    p=StdioServerParameters(command="/opt/lequtis-mcp/venv/bin/python",args=["/opt/lequtis-mcp/workstation_mcp.py",profile])
    async with stdio_client(p) as (r,w):
        async with ClientSession(r,w) as s:
            await s.initialize()
            tools={x.name for x in (await s.list_tools()).tools}
            assert {"workspace_info","workspace_skill_index","workspace_read_skill","workspace_knowledge_index","workspace_read_knowledge","workspace_terminal"}<=tools
            async def call(name,args={}):
                x=await s.call_tool(name,args); assert not x.isError,(name,x); return x.content[0].text
            info=json.loads(await call("workspace_info")); assert info["profile"]==profile
            res=json.loads(await call("workspace_terminal",{"argv":["/usr/bin/pwd"]})); assert res["exit"]==0 and "/home/agent" in res["output"]
            denied=await call("workspace_read_knowledge",{"path":"../../etc/shadow"}); assert "not_available" in denied
            skill=await call("workspace_read_skill",{"skill":"lequtis-harvest/capability-routing"}); assert "Capability Routing" in skill
            docs=await call("workspace_read_knowledge",{"path":"ARCHITECTURE.md"}); assert len(docs)>100
            print(profile,"MCP discovery, bound terminal, shared skill and knowledge, traversal denial: PASS",flush=True)
async def main():
    for profile in ("hermes","ab-bot","claude-code"): await check(profile)
asyncio.run(main())

