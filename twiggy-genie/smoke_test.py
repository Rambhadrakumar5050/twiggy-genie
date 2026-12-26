"""Direct MCP integration and security checks. Start the server before running."""
import asyncio, os, httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from contextlib import asynccontextmanager
import commerce as c

BASE=os.getenv("TEST_URL","http://127.0.0.1:8000")
def token(profile):
    with httpx.Client(trust_env=False) as cli:
        r=cli.post(BASE+"/api/eval/token",json=profile);r.raise_for_status();return r.json()["token"]
@asynccontextmanager
async def session(t):
    async with streamablehttp_client(BASE+"/mcp",headers={"Authorization":"Bearer "+t},httpx_client_factory=lambda **kw:httpx.AsyncClient(trust_env=False,**kw)) as (r,w,_):
        async with ClientSession(r,w) as s:
            await s.initialize();yield s
async def call(s,name,**args):
    r=await s.call_tool(name,args)
    assert not r.isError,(name,r.content)
    return r.structuredContent
async def rejected(s,name,**args):
    r=await s.call_tool(name,args);assert r.isError,(name,r.structuredContent)
async def main():
    profile={"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":300}
    a,b=token(profile),token(profile)
    with httpx.Client(trust_env=False) as cli:
        assert cli.post(BASE+"/mcp",json={}).status_code==401
        assert cli.get(BASE+"/api/cart").status_code==401
    async with session(a) as s, session(b) as other:
        tools=(await s.list_tools()).tools
        assert {t.name for t in tools}=={"search_restaurants","get_menu","add_to_cart","view_cart","preview_order","place_order","track_order","cancel_order"}
        assert all(t.inputSchema and t.outputSchema for t in tools)
        search=await call(s,"search_restaurants",max_price=300,max_eta=30,limit=40)
        assert search["dishes"] and all(d["price"]<=300 and d["eta_minutes"]<=30 and d["veg_type"]=="veg" and "peanut" not in d["allergens"] for d in search["dishes"])
        assert "description" not in str(search)
        chosen=search["dishes"][0]
        denied=[d for d in c.DISHES.values() if c.RESTAURANTS[d["restaurant_id"]]["city"]=="Bengaluru" and ("peanut" in d["allergens"] or d["veg_type"]!="veg" or not c.RESTAURANTS[d["restaurant_id"]]["is_open"])]
        for d in denied[:12]:await rejected(s,"add_to_cart",dish_id=d["id"])
        closed=next(r for r in c.RESTAURANTS.values() if r["city"]=="Bengaluru" and not r["is_open"])
        d=next(d for d in c.DISHES.values() if d["restaurant_id"]==closed["id"]);await rejected(s,"add_to_cart",dish_id=d["id"])
        await call(s,"get_menu",restaurant_id=chosen["restaurant_id"])
        await call(s,"add_to_cart",dish_id=chosen["id"])
        assert not (await call(other,"view_cart"))["items"]
        await rejected(s,"place_order",confirmation_id="fake")
        preview=await call(s,"preview_order")
        await rejected(other,"place_order",confirmation_id=preview["confirmation_id"])
        await call(s,"add_to_cart",dish_id=chosen["id"],operation="set",quantity=2)
        await rejected(s,"place_order",confirmation_id=preview["confirmation_id"])
        preview=await call(s,"preview_order")
        # Large orders require extra confirmation at the backend independent of the agent.
        if preview["requires_extra_confirmation"]:await rejected(s,"place_order",confirmation_id=preview["confirmation_id"])
        order=await call(s,"place_order",confirmation_id=preview["confirmation_id"],confirm_high_value=preview["requires_extra_confirmation"])
        await rejected(s,"place_order",confirmation_id=preview["confirmation_id"])
        await rejected(other,"track_order",order_id=order["order_id"])
        assert (await call(s,"track_order",order_id=order["order_id"]))["status"]=="PLACED"
        assert (await call(s,"cancel_order",order_id=order["order_id"]))["status"]=="CANCELLED"
        await call(s,"add_to_cart",dish_id=chosen["id"],quantity=100)
        p=await call(s,"preview_order");assert p["total"]>2000 and p["requires_extra_confirmation"]
        await rejected(s,"place_order",confirmation_id=p["confirmation_id"])
        await call(s,"add_to_cart",operation="clear")
    print("PASS: auth, eight MCP schemas, filters, injection data exclusion, diet/allergen/closed traps, user isolation, stale/replayed confirmation, high-value and cancellation")
if __name__=="__main__":asyncio.run(main())
