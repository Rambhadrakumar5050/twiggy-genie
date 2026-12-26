"""Explicit MCP output schemas. TypedDict leaves JSON-friendly dictionary results."""
from typing_extensions import TypedDict, NotRequired

class Dish(TypedDict):
    id:str
    dish_id:str
    restaurant_id:str
    restaurant_name:str
    cuisine:str
    name:str
    veg_type:str
    jain_friendly:bool
    spice_level:int
    allergens:list[str]
    price:int
    prep_minutes:int
    eta_minutes:int
    rating:float

class Restaurant(TypedDict):
    id:str
    name:str
    city:str
    cuisine:str
    lat:float
    lng:float
    rating:float
    open_hours:str
    is_open:bool
    price_band:int
    restaurant_id:NotRequired[str|None]
    min_price:NotRequired[int|None]
    eta_minutes:NotRequired[int|None]

class SearchResult(TypedDict):
    restaurants:list[Restaurant]
    dishes:list[Dish]
    count:int
    note:NotRequired[str|None]

class MenuResult(TypedDict):
    restaurant:Restaurant
    dishes:list[Dish]

class Item(Dish):
    quantity:int
    line_total:int

class Cart(TypedDict):
    items:list[Item]
    total:int
    currency:str
    budget:int
    eta_minutes:int
    over_budget:bool

class Preview(Cart):
    confirmation_id:str
    expires_at:float
    requires_extra_confirmation:bool
    message:str

class Order(Cart):
    order_id:str
    status:str
    created_at:float
