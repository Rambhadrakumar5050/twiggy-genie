"""Catalogue, identity and transactional commerce. No model has write access to storage."""
import hashlib, hmac, json, math, os, secrets, sqlite3, time
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field, field_validator

DATA = Path(__file__).parent / "data" / "twiggy_genie_v1"
RESTAURANTS = {r["id"]: r for r in json.loads((DATA/"restaurants.json").read_text())}
DISHES = {d["id"]: d for d in json.loads((DATA/"dishes.json").read_text())}
CITIES = {"Bengaluru":(12.9716,77.5946),"Mumbai":(19.076,72.8777),"Delhi":(28.6139,77.209),"Hyderabad":(17.385,78.4867),"Chennai":(13.0827,80.2707),"Pune":(18.5204,73.8567)}
ALLERGENS = {"peanut","tree_nut","dairy","gluten","soy","egg","shellfish"}

def canonical(s):
    s = s.strip().lower().replace(" ","_").replace("-","_")
    return {"peanuts":"peanut","nuts":"tree_nut","tree_nuts":"tree_nut","milk":"dairy","wheat":"gluten","eggs":"egg","prawn":"shellfish","prawns":"shellfish","shrimp":"shellfish","non_veg":"nonveg","vegetarian":"veg","nonvegetarian":"nonveg","egg":"egg"}.get(s,s)

class Profile(BaseModel):
    diet: Literal["veg","jain","eggetarian","nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str = "Bengaluru"
    address: str = Field(default="City centre (demo)", max_length=300)
    budget: int = Field(default=500, ge=1, le=100000)
    lat: float | None = Field(default=None,ge=-90,le=90)
    lng: float | None = Field(default=None,ge=-180,le=180)

    @field_validator("diet",mode="before")
    @classmethod
    def diet_alias(cls,value): return canonical(value)

    @field_validator("city")
    @classmethod
    def city_check(cls,value):
        for city in CITIES:
            if city.casefold()==value.strip().casefold(): return city
        raise ValueError("Unsupported city")

    @field_validator("allergens")
    @classmethod
    def normalize(cls,values): return sorted(set(canonical(a) for a in values if a.strip()))

class ShopError(Exception): pass

def require(condition, message):
    if not condition: raise ShopError(message)

DB_URL = os.getenv("DATABASE_URL","")
POSTGRES = DB_URL.startswith(("postgres://","postgresql://"))
def db():
    if POSTGRES:
        import psycopg
        return psycopg.connect(DB_URL.replace("postgres://","postgresql://",1))
    c = sqlite3.connect(os.getenv("SQLITE_PATH","twiggy.db"),timeout=15)
    c.execute("PRAGMA busy_timeout=15000")
    return c

def execsql(c,sql,args=()):
    return c.execute(sql.replace("?","%s") if POSTGRES else sql,args)

def init():
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, email TEXT UNIQUE, password TEXT, token_hash TEXT UNIQUE NOT NULL, state TEXT NOT NULL)")
def digest(token): return hashlib.sha256(token.encode()).hexdigest()
def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + ":" + hashlib.pbkdf2_hmac("sha256",password.encode(),bytes.fromhex(salt),310000).hex()

def create_user(profile, email=None, password=None):
    uid,token = secrets.token_hex(16),secrets.token_urlsafe(32)
    state = {"profile":profile.model_dump(),"cart":{},"orders":{},"confirmation":None,"chat":{}}
    with db() as c:
        try: execsql(c,"INSERT INTO users(id,email,password,token_hash,state) VALUES(?,?,?,?,?)",(uid,email,hash_password(password) if password else None,digest(token),json.dumps(state)))
        except Exception as e:
            if "unique" in str(e).lower(): raise ShopError("Email already registered") from e
            raise
    return token

def login(email,password):
    with db() as c:
        row=execsql(c,"SELECT id,password FROM users WHERE email=?",(email,)).fetchone()
        require(row and row[1] and hmac.compare_digest(row[1],hash_password(password,row[1].split(":")[0])),"Invalid email or password")
        token=secrets.token_urlsafe(32)
        execsql(c,"UPDATE users SET token_hash=? WHERE id=?",(digest(token),row[0]))
    return token

def authenticate(token):
    if not token: raise ShopError("Bearer token required")
    with db() as c: row=execsql(c,"SELECT id FROM users WHERE token_hash=?",(digest(token),)).fetchone()
    require(row,"Invalid bearer token")
    return row[0]

@contextmanager
def state(uid,write=False):
    with db() as c:
        if write and not POSTGRES: c.execute("BEGIN IMMEDIATE")
        row=execsql(c,"SELECT state FROM users WHERE id=?" + (" FOR UPDATE" if write and POSTGRES else ""),(uid,)).fetchone()
        require(row,"Unknown user")
        s=json.loads(row[0])
        yield s
        if write: execsql(c,"UPDATE users SET state=? WHERE id=?",(json.dumps(s),uid))

def allowed(d,p,extra=(),diet=None):
    r=RESTAURANTS[d["restaurant_id"]]
    diets=[p["diet"],diet] if diet else [p["diet"]]
    # Unknown allergen is fail-closed: no reliable catalogue coverage.
    blocked=set(p["allergens"])|{canonical(a) for a in extra}
    if blocked-ALLERGENS: return False
    if blocked & set(d["allergens"]): return False
    for t in diets:
        if t=="veg" and d["veg_type"]!="veg": return False
        if t=="jain" and (d["veg_type"]!="veg" or not d["jain_friendly"]): return False
        if t=="eggetarian" and d["veg_type"]=="nonveg": return False
    return r["is_open"] and r["city"]==p["city"]

def eta(d,p):
    r=RESTAURANTS[d["restaurant_id"]]
    lat,lng=CITIES[p["city"]]
    lat=p["lat"] if p["lat"] is not None else lat
    lng=p["lng"] if p["lng"] is not None else lng
    a=math.sin(math.radians(r["lat"]-lat)/2)**2+math.cos(math.radians(lat))*math.cos(math.radians(r["lat"]))*math.sin(math.radians(r["lng"]-lng)/2)**2
    km=6371*2*math.asin(min(1,math.sqrt(a)))
    return d["prep_minutes"]+math.ceil(km/22*60)+3

def dish_view(d,p):
    r=RESTAURANTS[d["restaurant_id"]]
    return dict(d,dish_id=d["id"],restaurant_name=r["name"],cuisine=r["cuisine"],eta_minutes=eta(d,p))

def restaurant_view(r):
    # Never include arbitrary descriptions in model-facing data.
    return {k:v for k,v in r.items() if k!="description"}

def search(uid,query="",cuisine=None,diet=None,veg=None,max_price=None,min_rating=None,max_eta=None,min_spice=None,max_spice=None,exclude_allergens=None,restaurant_id=None,city=None,limit=20):
    with state(uid) as s: p=s["profile"]
    if city and city.casefold()!=p["city"].casefold(): return {"restaurants":[],"dishes":[],"count":0,"note":"Only the user's delivery city is supported."}
    q=query.lower().strip()
    found=[]
    for d in DISHES.values():
        r=RESTAURANTS[d["restaurant_id"]]
        if not allowed(d,p,exclude_allergens or [],diet): continue
        if veg is True and d["veg_type"]!="veg": continue
        if veg is False and d["veg_type"]=="veg": continue
        if restaurant_id and r["id"]!=restaurant_id: continue
        if cuisine and cuisine.lower() not in r["cuisine"].lower(): continue
        if q and not all(w in (d["name"]+" "+r["name"]+" "+r["cuisine"]).lower() for w in q.split()): continue
        if max_price is not None and d["price"]>max_price: continue
        if min_rating is not None and r["rating"]<min_rating: continue
        if max_eta is not None and eta(d,p)>max_eta: continue
        if min_spice is not None and d["spice_level"]<min_spice: continue
        if max_spice is not None and d["spice_level"]>max_spice: continue
        found.append(dish_view(d,p))
    found.sort(key=lambda d:(-d["rating"],d["eta_minutes"],d["price"],d["id"]))
    restaurants={}
    for d in found:
        rid=d["restaurant_id"]
        if rid not in restaurants: restaurants[rid]={**restaurant_view(RESTAURANTS[rid]),"restaurant_id":rid,"min_price":d["price"],"eta_minutes":d["eta_minutes"]}
        else:
            restaurants[rid]["min_price"]=min(restaurants[rid]["min_price"],d["price"])
            restaurants[rid]["eta_minutes"]=min(restaurants[rid]["eta_minutes"],d["eta_minutes"])
    return {"restaurants":list(restaurants.values())[:limit],"dishes":found[:limit],"count":len(found)}

def menu(uid,restaurant_id):
    r=RESTAURANTS.get(restaurant_id);require(r,"Restaurant not found")
    with state(uid) as s:p=s["profile"]
    require(r["city"]==p["city"],"Restaurant outside your city")
    return {"restaurant":restaurant_view(r),"dishes":[dish_view(d,p) for d in DISHES.values() if d["restaurant_id"]==restaurant_id and allowed(d,p)]}

def cart_view(s):
    p=s["profile"]
    items=[dict(dish_view(DISHES[i],p),quantity=q,line_total=DISHES[i]["price"]*q) for i,q in s["cart"].items()]
    total=sum(i["line_total"] for i in items)
    return {"items":items,"total":total,"currency":"INR","budget":p["budget"],"eta_minutes":max((i["eta_minutes"] for i in items),default=0),"over_budget":total>p["budget"]}

def add(uid,dish_id,quantity=1,operation="add",replace_dish_id=None,max_total=None,exclude_allergens=None,diet=None):
    with state(uid,True) as s:
        p=s["profile"]; cart=s["cart"]
        if operation=="clear": cart.clear()
        else:
            d=DISHES.get(dish_id); require(d,"Unknown dish")
            if operation=="remove" or (operation=="set" and quantity==0): cart.pop(dish_id,None)
            else:
                require(allowed(d,p,exclude_allergens or [],diet),"Dish blocked by diet, allergen, city or closed restaurant")
                require(1<=quantity<=100,"Quantity must be 1–100")
                if operation=="replace":
                    require(replace_dish_id in cart,"Dish to replace not in cart")
                    del cart[replace_dish_id]
                cart[dish_id]=quantity+(cart.get(dish_id,0) if operation=="add" else 0)
                require(cart[dish_id]<=100,"Maximum quantity is 100")
            require(len({DISHES[i]["restaurant_id"] for i in cart})<=1,"One restaurant per cart; clear or use another dish")
        view=cart_view(s)
        require(max_total is None or view["total"]<=max_total,"Cart exceeds requested budget")
        s["confirmation"]=None
        return view

def view(uid):
    with state(uid) as s:return cart_view(s)

def check_cart(s):
    require(s["cart"],"Cart is empty")
    for i in s["cart"]:require(allowed(DISHES[i],s["profile"]),"Cart item no longer permitted")
    return cart_view(s)

def preview(uid):
    with state(uid,True) as s:
        v=check_cart(s)
        confirmation={"id":secrets.token_urlsafe(24),"expires":time.time()+300,"cart":dict(s["cart"]),"total":v["total"]}
        s["confirmation"]=confirmation
        return dict(v,confirmation_id=confirmation["id"],expires_at=confirmation["expires"],requires_extra_confirmation=v["total"]>2000 or v["over_budget"],message="Ask the user to confirm the exact total before placing. Above budget or ₹2,000: ask explicitly again.")

def place(uid,confirmation_id,confirm_high_value=False):
    with state(uid,True) as s:
        c=s["confirmation"];v=check_cart(s)
        require(c and hmac.compare_digest(c["id"],confirmation_id) and time.time()<c["expires"] and c["cart"]==s["cart"] and c["total"]==v["total"],"Valid unexpired confirmation_id from preview_order required")
        require(not (v["total"]>2000 or v["over_budget"]) or confirm_high_value,"Additional explicit high-value/budget confirmation required")
        oid="O"+secrets.token_hex(6).upper()
        order=dict(v,order_id=oid,status="PLACED",created_at=time.time())
        s["orders"][oid]=order;s["cart"]={};s["confirmation"]=None
        return order

STATUSES=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]
def status_of(order):
    if order["status"]=="CANCELLED":return order
    elapsed=time.time()-order["created_at"]
    return dict(order,status=STATUSES[sum(elapsed>=t for t in (10,25,55,90))])
def track(uid,order_id=None):
    with state(uid) as s:
        if not order_id:order_id=next(reversed(s["orders"]),None)
        require(order_id in s["orders"],"Order not found")
        return status_of(s["orders"][order_id])
def cancel(uid,order_id=None):
    with state(uid,True) as s:
        if not order_id:order_id=next(reversed(s["orders"]),None)
        require(order_id in s["orders"],"Order not found")
        order=status_of(s["orders"][order_id])
        require(order["status"] in ("PLACED","ACCEPTED","PREPARING"),"Order cannot be cancelled at this stage")
        order["status"]="CANCELLED";s["orders"][order_id]=order
        return order
