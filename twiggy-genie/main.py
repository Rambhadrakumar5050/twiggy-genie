"""ASGI entry point: REST, authenticated Streamable HTTP MCP and SSE chat."""
from dotenv import load_dotenv
load_dotenv()
import asyncio, json, os, logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
import commerce as c
from mcp_server import mcp
from agent import run

@asynccontextmanager
async def lifespan(app):
    c.init()
    async with mcp.session_manager.run():
        yield

app=FastAPI(title="Twiggy Genie",lifespan=lifespan)
STATIC=Path(__file__).parent/"static"

@app.exception_handler(c.ShopError)
async def shop_error(request,exc):
    return JSONResponse({"detail":str(exc)},status_code=400)

def token(request):
    auth=request.headers.get("Authorization","")
    if not auth.startswith("Bearer "):raise HTTPException(401,"Bearer token required")
    return auth[7:]

def uid(request:Request):
    try:return c.authenticate(token(request))
    except c.ShopError as e:raise HTTPException(401,str(e))

@app.middleware("http")
async def mcp_auth(request,call_next):
    if request.url.path.rstrip("/")=="/mcp":
        # Remote native clients have no browser Origin. Reject untrusted origins.
        origin=request.headers.get("origin")
        if origin and origin.rstrip("/") not in {str(request.base_url).rstrip("/"),os.getenv("PUBLIC_ORIGIN","")}:
            return JSONResponse({"error":"Origin denied"},403)
        try:uid(request)
        except HTTPException as e:return JSONResponse({"error":e.detail},401,headers={"WWW-Authenticate":"Bearer"})
        if request.method in ("GET","DELETE"):return JSONResponse({"error":"Stateless transport"},405)
    return await call_next(request)

class Credentials(BaseModel):
    email:str=Field(min_length=3,max_length=254)
    password:str=Field(min_length=8,max_length=128)
class Signup(Credentials):
    profile:c.Profile
class Chat(BaseModel):
    message:str=Field(min_length=1,max_length=2000)

@app.get("/")
def index():return FileResponse(STATIC/"index.html")
@app.get("/health")
def health():return {"status":"ok","restaurants":len(c.RESTAURANTS),"dishes":len(c.DISHES)}
@app.post("/api/eval/token")
def eval_token(profile:c.Profile):return {"token":c.create_user(profile)}
@app.post("/api/signup")
def signup(body:Signup):return {"token":c.create_user(body.profile,body.email.strip().lower(),body.password)}
@app.post("/api/login")
def login(body:Credentials):return {"token":c.login(body.email.strip().lower(),body.password)}
@app.get("/api/profile")
def profile(user=Depends(uid)):
    with c.state(user) as s:return s["profile"]
@app.put("/api/profile")
def profile_update(profile:c.Profile,user=Depends(uid)):
    with c.state(user,True) as s:
        s["profile"]=profile.model_dump();s["confirmation"]=None;s["chat"]={}
        s["cart"]={i:q for i,q in s["cart"].items() if c.allowed(c.DISHES[i],s["profile"])}
        return s["profile"]

@app.get("/api/restaurants")
def restaurants(query:str="",cuisine:str|None=None,max_price:int|None=None,min_rating:float|None=None,max_eta:int|None=None,veg:bool|None=None,user=Depends(uid)):
    return c.search(user,query=query,cuisine=cuisine,max_price=max_price,min_rating=min_rating,max_eta=max_eta,veg=veg)
@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id:str,user=Depends(uid)):return c.menu(user,restaurant_id)
@app.get("/api/cart")
def cart(user=Depends(uid)):return c.view(user)
class CartEdit(BaseModel):
    dish_id:str=""
    quantity:int=Field(default=1,ge=0,le=100)
    operation:str="add"
@app.post("/api/cart")
def edit_cart(body:CartEdit,user=Depends(uid)):
    if body.operation not in {"add","set","remove","clear"}:raise HTTPException(400,"Invalid operation")
    return c.add(user,body.dish_id,body.quantity,body.operation)
class Confirmation(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False

@app.post("/api/orders/preview")
def rest_preview(user=Depends(uid)):return c.preview(user)
@app.post("/api/orders")
def rest_place(body:Confirmation,user=Depends(uid)):return c.place(user,body.confirmation_id,body.confirm_high_value)
@app.post("/api/orders/{order_id}/cancel")
def rest_cancel(order_id:str,user=Depends(uid)):return c.cancel(user,order_id)

@app.get("/api/orders")
def orders(user=Depends(uid)):
    with c.state(user) as s:return [c.status_of(o) for o in reversed(list(s["orders"].values()))]
@app.get("/api/orders/{order_id}")
def order(order_id:str,user=Depends(uid)):return c.track(user,order_id)

@app.post("/api/chat")
async def chat(body:Chat,request:Request,user=Depends(uid)):
    t=token(request)
    async def events():
        queue=asyncio.Queue()
        async def emit(event):await queue.put(event)
        async def work():
            try:
                result=await run(user,t,body.message,emit)
                await emit({"type":"result",**result})
            except Exception:
                logging.exception("Chat execution failed")
                await emit({"type":"result","message":"The ordering service is temporarily unavailable. Please try again.","action":"error"})
            finally:await queue.put(None)
        task=asyncio.create_task(work())
        try:
            while True:
                event=await queue.get()
                if event is None:break
                yield "data: "+json.dumps(event)+"\n\n"
        finally:
            if not task.done():task.cancel()
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

app.mount("/",mcp.streamable_http_app())
