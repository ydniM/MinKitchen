/* ============================ ICONS (inline SVG) ============================ */
const SVG=(p,extra="")=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ${extra}>${p}</svg>`;
const ICONS={
  search: SVG('<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>'),
  plus: SVG('<path d="M12 5v14M5 12h14"/>'),
  copy: SVG('<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4V5a1 1 0 0 1 1-1h10v1"/>'),
  menu: SVG('<circle cx="12" cy="5" r="1.7" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.7" fill="currentColor" stroke="none"/><circle cx="12" cy="19" r="1.7" fill="currentColor" stroke="none"/>'),
  check: SVG('<path d="M20 6 9 17l-5-5"/>'),
  x: SVG('<path d="M18 6 6 18M6 6l12 12"/>'),
};

/* ============================ CONSTANTS ============================ */
const LOCATIONS = ["Fridge","Freezer","Pantry"];
const INV_CATS = ["Protein","Vegetable","Fruit","Dairy","Grain/Starch","Oils & Fats","Baking","Sauce/Condiment","Canned & Jarred","Frozen","Herbs & Spices","Nuts & Seeds","Beverage","Other"];
const REC_CATS = ["Main","Side","Rice/Grain","Pasta","Noodles","Curry","Soup","Salad","Breakfast","Snack","Dessert","Sauce","Other"];
const UNITS = ["","count","lb","oz","g","cup","fl oz","tbsp","tsp","can","jar","bag","box","bunch","package","mL"];
/* ============================ FOOD PICTURES ============================
   Drawings from OpenMoji (openmoji.org, CC BY-SA 4.0), all in Food.svg. The first line whose words are in the name wins, so dishes come before
   ingredients ("banana bread" is bread). Anything else gets its category's picture, which is
   a basket or a plate where no single food would be true. */
const art=id=>`<svg class="food" aria-hidden="true"><use href="Food.svg#${id}"/></svg>`;
const FOOD_WORDS=`
can: tomato paste, tomato sauce, crushed tomato, diced tomato, canned, coconut milk, coconut cream, condensed milk, evaporated milk, refried beans, pumpkin puree, water chestnut, bamboo shoot, artichoke heart
bread: sandwich bread, hamburger bun, burger bun, hot dog bun, slider bun
nut: trail mix
jarbrown: better than bouillon, curry powder, mustard seed, chili powder, chili seasoning
candy: peanut butter cup
jarpurple: grape jelly, grape jam, blueberry jam, blackberry jam
carton: creamer
coffee: coffee, espresso, cold brew
tea: tea, matcha, hot chocolate, chai
cheese: cream cheese
chocolate: chocolate chip, chocolate chunk
hotdog: hot dog, hotdog, corn dog, bratwurst
box: mix, curry roux, bouillon, stock cube, gelatin, cracker, graham, granola bar, protein bar, cereal bar, puff pastry, pie crust, chicken nugget, nugget, fish stick, hash brown
box: rice cake
plate: chip
pot: butter chicken soup, soup, stew, chili con carne, broth, stock, dal, daal, porridge, oatmeal, chowder, congee
jarorange: jam, jelly, marmalade, preserves, salsa, peanut butter, almond butter, cashew butter, nut butter, curry paste, buffalo sauce
candy: candy, gummy, gummies, sprinkles
curry: curry, tikka, korma, vindaloo, butter chicken
soy: soy sauce, tamari, fish sauce, oyster sauce, hoisin, teriyaki, worcestershire, liquid aminos
oil: oil, cooking spray
bottle: vinegar, mirin, syrup, sriracha, hot sauce, bbq sauce, barbecue sauce, molasses, vanilla extract, extract
jargreen: wasabi, pesto, chimichurri, relish, pickle, pickled jalapeno, salsa verde, green chutney
jarred: pasta sauce, pizza sauce, marinara, ketchup, gochujang, harissa, chili crisp, chili sauce, chili garlic sauce, cranberry sauce, sun dried tomato
jaryellow: aioli, mustard, mayo, mayonnaise, ghee, tahini, applesauce, apple sauce, honey mustard
jar: sauce, dressing, ranch, garlic powder, onion powder, garlic salt, onion salt, protein powder, bread flour, rice flour, corn flour, almond flour, coconut flour, coconut sugar, potato starch, tartar, gravy, tzatziki
jarbrown: chili powder, chili flake, pepper flake, crushed red pepper, red pepper powder, gochugaru, white pepper, black pepper, lemon pepper, ground pepper, peppercorn, ground ginger, ginger powder, star anise, saffron, sesame seed, chia seed, poppy seed, flax seed, flaxseed, pumpkin pie spice, seasoning, spice, miso, nutella, cinnamon sugar
greenchili: green chili, green chile
chili: chili pepper, thai chili, red chili, bird chili, bird's eye chili, fresno chili, dried chili, chilis, chilies, habanero
pot: chili
flatbread: rice paper
sweetpotato: sweet potato, yam
fries: fries, french fry
rice: fried rice, bibimbap
friedegg: fried egg, scrambled egg, omelette, omelet, frittata
dumpling: dumpling, gyoza, samosa, pierogi, potsticker, wonton, empanada
pancakes: pancake, crepe
waffle: waffle
pizza: pizza, calzone
burger: burger, hamburger, slider
taco: taco, nacho
burrito: burrito, wrap, enchilada, quesadilla, spring roll, egg roll, summer roll
wrap: gyro, shawarma, kebab, pita
sandwich: sandwich, blt, panini
sushi: sushi, nigiri, sashimi
onigiri: onigiri, rice ball
falafel: falafel, meatball
bagel: bagel
croissant: cinnamon roll, croissant
pretzel: pretzel
donut: donut, doughnut
muffin: muffin, cupcake, scone
cookie: cookie, biscuit
pie: pie, quiche, tart, cobbler
mochi: mochi, dango
cake: cake, brownie, cheesecake, tiramisu
custard: pudding, custard, flan
pasta: pasta, spaghetti, linguine, fettuccine, penne, macaroni, mac and cheese, mac & cheese, mac n cheese, lasagna, alfredo, carbonara, orzo, ziti, ravioli, gnocchi, rigatoni
noodles: noodle, ramen, udon, soba, pho, lo mein, pad thai, chow mein, japchae, vermicelli
jarred: kimchi
jar: sauerkraut
salad: salad, slaw, coleslaw
baguette: baguette
flatbread: naan, roti, chapati, tortilla, flatbread, lavash
bread: bread, bun, brioche, loaf, sourdough, toast, dough, crouton
jar: breadcrumb, bread crumb, panko, baking powder, baking soda, corn starch, cornstarch, cornmeal, sugar, flour, stevia, sweetener
plate: meatloaf, shepherd's pie
popcorn: popcorn
icecream: ice cream, sorbet, gelato, frozen yogurt
carton: heavy cream, whipping cream, half and half, half & half, half-and-half, creamer, buttermilk, eggnog, oat milk, almond milk, soy milk, coconut water, egg white, sour cream, whipped cream, cream
bowl: yogurt, yoghurt, cereal, oat, granola, hummus, bowl
rice: rice, risotto, biryani, pilaf, couscous, quinoa
garlic: garlic clove, clove garlic, minced garlic
jarbrown: turmeric, cumin, coriander seed, ground coriander, masala, cinnamon, nutmeg, clove, cardamom, paprika, cayenne, cocoa, allspice, yeast, vanilla, five spice, sumac, za'atar, msg, italian herb
basket: green bean, bean sprout
greens: butter lettuce, spinach, lettuce, romaine, kale, cabbage, bok choy, greens, chard, arugula, collard, brussels sprout, bean sprout
beans: butter bean, black bean, pinto bean, white bean, cannellini, bean, lentil, edamame, kidney
tofu: tofu, tempeh, paneer, halloumi
egg: egg
sake: sake
wine: wine
soda: ginger ale, ginger beer, root beer
beer: ale
beer: beer, cider, lager, hard seltzer
soda: soda, cola, coke, pepsi, sprite, smoothie, milkshake
water: water, seltzer
drink: juice, lemonade, kombucha, sports drink
salt: salt
chocolate: chocolate
coconut: coconut
butter: butter, margarine
cheese: cheese, parmesan, cheddar, mozzarella, feta, ricotta, swiss, gruyere, provolone, brie, gouda, queso
carton: milk, kefir
crab: crab
lobster: lobster, crawfish
squid: squid, calamari, octopus
oyster: oyster, clam, mussel, scallop
shrimp: shrimp, prawn
fish: fish, salmon, tuna, cod, tilapia, halibut, trout, sardine, anchovy, anchovies, mackerel
bacon: bacon, pancetta, prosciutto
mince: ground beef, ground chicken, ground turkey, ground pork, ground meat, ground lamb, ground sausage, minced beef, minced pork, minced chicken, mince
poultry: chicken, turkey, duck
meat: beef, pork, steak, lamb, ham, sausage, chorizo, brisket, ribs, veal, pepperoni, salami, jerky
garlic: garlic
chickpeas: chickpea, garbanzo, garbanzo bean
greenchili: jalapeno, serrano, poblano, green chili, green chile, green chilies, green chilli, anaheim, shishito, padron
chili: chilli, chillies, chile, cayenne pepper, red pepper paste
greenpepper: green bell pepper, green pepper, green capsicum, banana pepper
pepper: red pepper, orange pepper, yellow pepper, bell pepper, stuffed pepper, sweet pepper, mini pepper, capsicum, peppers
jarbrown: pepper
greenonion: green onion, scallion, spring onion, leek, chive
redonion: red onion, shallot
onion: onion
ginger: ginger, galangal
tomato: tomato, tomatoes
potato: potato, potatoes
carrot: carrot
cucumber: cucumber, zucchini, courgette
broccoli: broccoli, cauliflower, broccolini
corn: corn, corn on the cob
eggplant: eggplant, aubergine
mushroom: mushroom, shiitake, portobello
peas: pea
radish: radish, beet, turnip, daikon
avocado: avocado, guacamole
olive: olive
herb: herb, basil, cilantro, coriander, parsley, mint, dill, oregano, thyme, rosemary, sage, tarragon, bay leaf, bay leaves, methi, curry leaves, lime leaf, lime leaves, lemongrass
grapefruit: grapefruit
grapes: grape, raisin
pineapple: pineapple
lime: lime
lemon: lemon
orange: orange, clementine, tangerine, mandarin
banana: banana, plantain
apple: apple
pear: pear
peach: peach, nectarine, apricot
strawberry: strawberry, strawberries
blueberries: blueberry, blueberries, mixed berries, frozen berries, berries
cherries: cherry, cherries
pomegranate: pomegranate
mango: mango
watermelon: watermelon
melon: melon, cantaloupe, honeydew
kiwi: kiwi
honey: honey
peanuts: peanut
nut: cashew, almond, walnut, pecan, pistachio, hazelnut, chestnut, macadamia, nut, seed
ice: ice`.trim().split("\n").map(l=>{ const [id,words]=l.split(": ");
  return [id,new RegExp("(^|[^a-z])("+words.split(", ").sort((a,b)=>b.length-a.length).join("|")+")(s|es)?([^a-z]|$)")]; });
const CAT_ART={
  "Protein":"basket","Vegetable":"basket","Fruit":"basket","Dairy":"carton","Grain/Starch":"wheat","Oils & Fats":"oil","Baking":"jar",
  "Sauce/Condiment":"jar","Canned & Jarred":"can","Frozen":"ice","Herbs & Spices":"jarbrown","Nuts & Seeds":"nut","Beverage":"soda","Other":"basket",
  "Main":"pan","Rice/Grain":"rice","Pasta":"pasta","Noodles":"noodles","Curry":"curry","Soup":"pot","Salad":"salad","Dessert":"cake","Sauce":"jar"
};
function foodId(name,cat){ const n=norm(name).normalize("NFD").replace(/[\u0300-\u036f]/g,""), hit=FOOD_WORDS.find(([,re])=>re.test(n)); return hit?hit[0]:CAT_ART[cat]||"plate"; }
const foodArt=(name,cat)=>art(foodId(name,cat));
const STATUS={OUT:"Out",LOW:"Low",EXPIRED:"Expired"};
/* "Dec 30", with the year only when it's another year and more than six months away. */
function shortDate(iso){ return fmtDate(iso).replace(Math.abs(daysUntil(iso))<183?/, \d{4}$/:", "+new Date().getFullYear(),""); }
/* The best-by date: bold when it's close, a red label when it's past, plain text otherwise. */
function bestBy(item){ const fr=freshness(item.bestBy); if(!fr) return {text:"",chip:""};
  const dd=daysUntil(item.bestBy), d=esc(shortDate(item.bestBy));
  if(fr.c==="ok") return {text:`<span>best by ${d}</span>`,chip:""};
  return {text:"",chip:`<span class="chip ${dd<0?"exp":"low"}">${dd<0?"Expired "+d:dd===0?"Use today":dd===1?"Use by tomorrow":`Use by ${d}`}</span>`}; }
/* What's left out of what it started with, from 0 to 1. */
function leftOver(now,start){ return Math.max(0,Math.min(1,num(now)/(num(start)||num(now)||1))); }
/* A jar or a tub, filled as high as what's left, with the food on its label. Their shapes (#jarShape
   and #tubShape) are in index.html. A food whose picture is a jar gets a spoonful of it instead. */
const wave=(y,w,step)=>`<path class="filling" d="M0 ${y.toFixed(1)}q${step/2}-4 ${step} 0${`t${step} 0`.repeat(w/step-1)}V96H0z"/>`;
const lid=n=>"lid"+(n+Math.floor(n/4))%4;   // moves on one more after every four, so a column doesn't end up all one color
function jarArt(i){ const left=leftOver(i.qty,i.startQty);
  return `<div class="jar"><svg viewBox="0 0 80 92" aria-hidden="true"><use href="#jarShape" class="glass"/>${left?`<g clip-path="url(#jarClip)">${wave(89-60*left,80,20)}</g>`:""}<use href="#jarShape" class="line"/><rect x="15.5" y="34" width="49" height="46" rx="4" class="label"/><rect x="11" y="6" width="58" height="15" rx="4.5" class="lid"/></svg>${art(foodId(i.name,i.category).replace(/^jar/,"spoonjar"))}</div>`; }
function tubArt(p){ const left=leftOver(p.servings,p.startServings);
  return `<div class="tub"><svg viewBox="0 0 128 96" aria-hidden="true"><use href="#tubShape" class="glass"/>${left?`<g clip-path="url(#tubClip)">${wave(92-62*left,128,32)}</g>`:""}<use href="#tubShape" class="line"/><rect x="33" y="30" width="62" height="56" rx="4" class="label"/><rect x="3" y="10" width="122" height="14" rx="5" class="lid"/></svg>${foodArt(p.name,p.category)}</div>`; }
/* Approx grams per US cup (236.6 ml) for common uncooked/dry ingredients, so the app can
   convert volume<->weight by name (e.g. rice in cups vs a bag logged in lb). Most specific
   (longest) name match wins. Approximate cooking references; the manual field overrides these. */
const DENSITY_G_PER_CUP = [
  ["basmati rice",190],["jasmine rice",195],["brown rice",190],["arborio rice",200],["sushi rice",195],["white rice",190],["rice",190],
  ["all-purpose flour",120],["bread flour",127],["whole wheat flour",120],["almond flour",96],["chickpea flour",92],["besan",92],["flour",120],
  ["powdered sugar",120],["brown sugar",220],["granulated sugar",200],["sugar",200],
  ["kosher salt",240],["sea salt",250],["table salt",273],["salt",273],
  ["rolled oats",90],["oats",90],["quinoa",170],["couscous",175],["semolina",167],["cornmeal",160],
  ["corn starch",128],["cornstarch",128],["baking soda",220],["baking powder",220],["cocoa",85],
  ["red lentils",200],["green lentils",192],["lentils",192],["dal",192],["chickpeas",200],["chana",200],["black beans",190],["green beans",110],["beans",190],
  ["panko",60],["breadcrumbs",108],["shredded coconut",80],
  ["honey",340],["maple syrup",322],["peanut butter",258],
  ["butter",227],["ghee",208],["olive oil",216],["avocado oil",216],["coconut oil",218],["vegetable oil",218],["oil",216],["buttermilk",245],["rice vinegar",239],["vinegar",239],["soy sauce",255],["broth",240],["stock",240],
  ["coconut milk",240],["coconut water",240],["milk",240],["yogurt",245],["water",236],["heavy cream",238],["cream",238],
  ["cashews",130],["cashew",130],["almonds",143],["walnuts",117],["pecans",99],["peanuts",146],["pine nuts",135],["pistachios",123],["nuts",130],
  ["raisins",145],["dates",147],["cranberries",120],["shredded cheese",113],["parmesan",100],["frozen peas",140],["peas",140],["corn",165],["chocolate chips",170],["sesame seeds",144],["flaxseed",168],["chia",163],
  ["garam masala",108],["chili powder",112],["kashmiri chili",95],["red chili",95],["chilli",95],["cumin",100],["coriander",78],["turmeric",130],["paprika",108],["cinnamon",125],["cardamom",90],["cloves",96],["clove",96],["mustard",150],["fennel",90],["black pepper",118],["peppercorn",118],["nutmeg",112],["bay leaf",18],["asafoetida",120],["hing",120],["kasuri methi",30],["methi",30],["fenugreek",120],["curry leaves",20],["ground ginger",84],["cayenne",112],["spice",100],
];
/* The row whose name is the longest one in `name`, as whole words: "oil" isn't in "boiled eggs". */
function bestRow(rows,name){ const n=norm(name); let best=null;
  for(const row of rows) if(n.includes(row[0])&&(!best||row[0].length>best[0].length)&&new RegExp("(^|[^a-z])"+row[0]+"(s|es)?([^a-z]|$)").test(n)) best=row;
  return best; }
function autoDensity(name){ const row=bestRow(DENSITY_G_PER_CUP,name); return row?row[1]/236.588:null; }
/* tab, label, line icon (24 by 24) */
const NAV=[
  ["prepped","Prepped",'<path d="M3 11h18a9 9 0 0 1-18 0z"/><path d="M9 7.5c-1.2-1.4 1.2-2.6 0-4M15 7.5c-1.2-1.4 1.2-2.6 0-4"/>'],
  ["inventory","Inventory",'<path d="M7 7c0 2-2 2-2 4.5V18a3 3 0 0 0 3 3h8a3 3 0 0 0 3-3v-6.5C19 9 17 9 17 7z"/><path d="M6 3h12v4H6zM5 13h14"/>'],
  ["recipes","Recipes",'<path d="M12 6.5C10 5 7 4.5 3 4.5V18c4 0 7 .5 9 2 2-1.5 5-2 9-2V4.5c-4 0-7 .5-9 2z"/><path d="M12 6.5V20"/>'],
  ["restock","Restock",'<path d="M6 7h15l-2 8H8z"/><path d="M2 4h3l3 11-1.5 3H19"/><circle cx="9" cy="21" r=".6"/><circle cx="17" cy="21" r=".6"/>']];

/* ============================ DATA (saved on GitHub) ============================
   The kitchen is one file in a private GitHub repo. This page reads and writes it with an
   access key that only opens that repo. A copy stays in this browser, so MinKitchen opens
   right away and without internet, and changes wait here until GitHub has them. */
if(window.top!==window.self) throw new Error("MinKitchen can't run inside another page.");   // the page holds the key
const REPO="ydniM/MinKitchen-Data", KINDS=["prepped","inventory","recipes"];
const REPO_URL="https://api.github.com/repos/"+REPO, FILE_URL=REPO_URL+"/contents/kitchen_data.json";
const NEW_KEY_URL="https://github.com/settings/personal-access-tokens/new?name=MinKitchen&expires_in=none&contents=write";
const SAVE_DELAY=1000, CHECK_EVERY=20000, REQUEST_LIMIT=30000;
const WIN_ID=uid(), WAITING="minkitchen-waiting-";
let KEY=localStorage.getItem("minkitchen-key")||"";
let DB=null;
let BASE="", SHA="";             // the kitchen as GitHub last had it, and GitHub's name for that version
let ETAG="";                     // lets GitHub answer "nothing new" without sending the kitchen
let oldSha="", oldUntil=0;       // GitHub can still hand out the version before our own save for a moment
let saveTimer=null, saving=false, dirty=false, held=true, savedMsg="", started=false;

class Trouble extends Error{ constructor(kind){ super(kind); this.kind=kind; } }   // "key", "access", "busy", "offline" or "damaged"

/* Gives up after a while, because a phone that sleeps in the middle can leave a request
   hanging forever, and nothing would save after that. */
async function github(url,options={}){
  try{ return await fetch(url,{cache:"no-store",signal:AbortSignal.timeout(REQUEST_LIMIT),...options,
    headers:{Accept:"application/vnd.github+json",Authorization:"Bearer "+KEY,"X-GitHub-Api-Version":"2022-11-28",...options.headers}}); }
  catch(e){ throw new Trouble("offline"); }
}
async function troubleWith(r){
  let msg=""; try{ msg=(await r.json()).message||""; }catch(e){}
  if(r.status===401) return new Trouble("key");
  if(r.status===404||(r.status===403&&!/rate limit/i.test(msg))) return new Trouble("access");
  return new Trouble("busy");
}
/* The kitchen on GitHub: {text, sha, etag}, "same" if it hasn't changed, or null if there isn't one yet. */
async function load(ifChanged){
  const r=await github(FILE_URL,ifChanged&&ETAG?{headers:{"If-None-Match":ETAG}}:{});
  if(r.status===304) return "same";
  if(r.status===404){                     // GitHub says this for a missing file, and for a key that can't open the repo
    const repo=await github(REPO_URL); if(repo.ok) return null; throw await troubleWith(repo); }
  if(!r.ok) throw await troubleWith(r);
  try{
    const d=await r.json(), etag=r.headers.get("ETag")||"";
    if(d.encoding!=="none") return {text:fromBase64(d.content), sha:d.sha, etag};
    const big=await github(REPO_URL+"/git/blobs/"+d.sha,{headers:{Accept:"application/vnd.github.raw+json"}});   // over 1 MB
    if(!big.ok) throw await troubleWith(big);
    return {text:await big.text(), sha:d.sha, etag};
  }catch(e){ throw e instanceof Trouble?e:new Trouble("offline"); }     // cut off partway
}
const putOptions=(text,sha)=>({method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify({message:"Update kitchen",content:toBase64(text),...(sha?{sha}:{})})});
function toBase64(text){ const b=new TextEncoder().encode(text); let s=""; for(let i=0;i<b.length;i+=0x8000) s+=String.fromCharCode(...b.subarray(i,i+0x8000)); return btoa(s); }
function fromBase64(s){ return new TextDecoder().decode(Uint8Array.from(atob(s.replace(/\s/g,"")),c=>c.charCodeAt(0))); }
/* The name GitHub gives to exactly this text. */
async function shaOf(text){ const b=new TextEncoder().encode(text), head=new TextEncoder().encode("blob "+b.length+"\0"), all=new Uint8Array(head.length+b.length);
  all.set(head); all.set(b,head.length); return [...new Uint8Array(await crypto.subtle.digest("SHA-1",all))].map(x=>x.toString(16).padStart(2,"0")).join(""); }
/* A kitchen from its file's text. Null if it's damaged or some other file. */
function readKitchen(text){ try{ const d=JSON.parse(text);
  return KINDS.every(k=>Array.isArray(d[k])&&d[k].every(x=>x&&typeof x==="object"&&!Array.isArray(x)))?ensureIds(d):null; }catch(e){ return null; } }

/* ---- opening ---- */
async function boot(){
  await keyFromLink();
  if(!KEY){ showConnect(); return; }
  let kept=null; try{ kept=JSON.parse(localStorage.getItem("minkitchen-saved")); }catch(e){}
  const d=kept&&readKitchen(kept.data);
  if(d){ DB=d; BASE=kept.data; SHA=kept.sha; saveTidied(); start(); refreshIfStale(); return; }
  try{ const got=await load();
    if(!got){ showImport(); return; }
    adopt(got); start(); }
  catch(e){ if(e.kind==="key"||e.kind==="access") showConnect(e.kind); else showConnError(e.kind==="damaged"); }
}
/* The phone gets its key from the code shown under "Set up phone", in the part of the address
   after #, which is never sent anywhere. It only replaces a key that works if it works too. */
async function keyFromLink(){
  const m=location.hash.match(/^#key=(\w+)$/); if(!m) return;
  history.replaceState(null,"",location.pathname);
  const before=KEY; KEY=m[1];
  if(before&&before!==KEY){ try{ await load(); }catch(e){ KEY=before; return; } }
  localStorage.setItem("minkitchen-key",KEY);
}
function start(){
  started=true;
  document.getElementById("cover").style.display="none";
  initChrome(); restorePlace(); layers();
  /* This window holds a lock while it's open. Changes left behind by a window that closed (or
     lost its internet) before they saved are picked up as soon as that window's lock is free. */
  if(navigator.locks){
    navigator.locks.request(WAITING+WIN_ID,()=>new Promise(()=>{}));
    Object.keys(localStorage).filter(k=>k.startsWith(WAITING)&&k!==WAITING+WIN_ID).forEach(k=>navigator.locks.request(k,()=>pickUp(k)));
  }
  setInterval(()=>{ if(!document.hidden) refreshIfStale(); },CHECK_EVERY);
  if("serviceWorker" in navigator) navigator.serviceWorker.register("Service Worker.js").catch(()=>{});
  checkVersion();
}
function pickUp(k){
  try{ const left=JSON.parse(localStorage.getItem(k)); if(!left) return;
    DB=merge(JSON.parse(left.base),JSON.parse(left.mine),DB); save(); render();
    if(held) localStorage.removeItem(k); }catch(e){}
}
const outdated=got=>got.sha===oldSha&&Date.now()<oldUntil;
/* Shows a version that came from GitHub. */
function adopt(got){
  const d=readKitchen(got.text); if(!d) throw new Trouble("damaged");
  DB=d; BASE=JSON.stringify(JSON.parse(got.text)); SHA=got.sha; ETAG=got.etag; keepCopy(); saveTidied();
}
/* An older file can need ids and the like (see ensureIds). Every device has to agree on those. */
function saveTidied(){ if(JSON.stringify(DB)!==BASE) save(); }
function keepCopy(){ try{ localStorage.setItem("minkitchen-saved",JSON.stringify({sha:SHA,data:BASE})); }catch(e){ localStorage.removeItem("minkitchen-saved"); } }
/* Keeps this window's unsaved changes in the browser too. */
function holdChanges(){ try{ localStorage.setItem(WAITING+WIN_ID,JSON.stringify({base:BASE,mine:JSON.stringify(DB)})); held=true; }catch(e){ held=false; } }

function ensureIds(d=DB){
  /* Every item needs its own plain letters-and-numbers id (the page builds buttons from it). */
  const seen=new Set();
  KINDS.forEach(k=>{ (d[k]||(d[k]=[])).forEach(x=>{ if(!x.id || !/^[a-z0-9]+$/i.test(String(x.id)) || seen.has(String(x.id))) x.id=uid(); x.id=String(x.id); seen.add(x.id); }); });
  d.inventory.forEach(i=>{ if(i.startQty===undefined) i.startQty=num(i.qty); });
  d.prepped.forEach(p=>{ if(p.startServings===undefined) p.startServings=num(p.servings); });
  d.recipes.forEach(r=>{
    if(!r.sections) r.sections=[{title:"", items:(r.ingredients||[]).map(x=>({alts:[{parts:[{name:x.name||"",amount:x.amount||"",prep:""}]}]}))}];
    delete r.ingredients;
    (r.sections||[]).forEach(sec=>(sec.items||[]).forEach(it=>{ (it.alts||[]).forEach((a,ai)=>{ if(a && !a.parts) it.alts[ai]={parts:[{name:a.name||"",amount:a.amount||"",prep:a.prep||""}]}; }); }));
  });
  return d;
}

/* ---- two devices ---- */
/* Puts the changes between `base` and `mine` on top of `theirs`, field by field. When both
   devices changed the same thing, this one's version stays and a message shows the other's
   (a recipe is kept twice). Something deleted on one device but changed on the other is kept. */
const TOGETHER={inventory:["qty","unit","startQty","alertAt","packs","each"],prepped:["servings","startServings"],recipes:[]};
function merge(base,mine,theirs){
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b), out={...theirs};
  KINDS.forEach(k=>{
    const was=new Map((base[k]||[]).map(x=>[x.id,x])), ours=new Map((mine[k]||[]).map(x=>[x.id,x])), list=[];
    const kept=x=>showNote(`\u201c${x.name||"Something"}\u201d was deleted on one device and changed on the other, so it was kept.`);
    (theirs[k]||[]).forEach(t=>{
      const m=ours.get(t.id), b=was.get(t.id); ours.delete(t.id);
      if(!m){ if(b&&same(t,b)) return; list.push(t); if(b) kept(t); }
      else if(same(m,t)||(b&&same(m,b))) list.push(t);
      else if(b&&same(t,b)) list.push(m);
      else list.push(...mergeItem(k,b||{},m,t,same));
    });
    ours.forEach(m=>{ const b=was.get(m.id); if(b&&same(m,b)) return; list.push(m); if(b) kept(m); });
    out[k]=list; });
  if(lastBackup(mine,theirs)) out.lastBackup=lastBackup(mine,theirs);
  return out;
}
/* The newest backup either of two kitchens knows about. */
function lastBackup(a,b){ return [a.lastBackup||"",b.lastBackup||""].sort()[1]; }
function mergeItem(k,b,m,t,same){
  const out={...t}, groups=new Map(), clash=[];
  new Set([...Object.keys(b),...Object.keys(m),...Object.keys(t)]).forEach(f=>{ const g=TOGETHER[k].includes(f)?"amount":f; groups.set(g,[...(groups.get(g)||[]),f]); });
  groups.forEach((fields,g)=>{
    const part=x=>fields.map(f=>x[f]===undefined?null:x[f]);
    if(same(part(m),part(b))) return;
    fields.forEach(f=>{ if(m[f]===undefined) delete out[f]; else out[f]=m[f]; });
    if(!same(part(t),part(b))&&!same(part(t),part(m))&&g!=="lastMade") clash.push(g);
  });
  if(!clash.length) return [out];
  if(k==="recipes"){
    showNote(`\u201c${m.name}\u201d was changed on two devices. Both versions are in Recipes.`);
    return [out,{...t,id:uid(),name:(t.name||"Recipe")+" (other device)"}]; }
  const say=(x,g)=>g==="amount"?(k==="prepped"?servStr(x.servings):qtyStr(x)):/^(bestBy|dateIn|dateMade)$/.test(g)?fmtDate(x[g])||"no date":typeof x[g]==="object"&&x[g]?`${x[g].an} ${x[g].au} = ${x[g].bn} ${x[g].bu}`:String(x[g]||"nothing");
  clash.map(g=>[say(m,g),say(t,g)]).filter(([a,o])=>a!==o).forEach(([a,o])=>showNote(`\u201c${m.name}\u201d was changed on two devices. This one\u2019s change was kept: ${a}. The other one said: ${o}.`));
  return [out];
}

/* ---- saving ---- */
function save(){ dirty=true; holdChanges(); clearTimeout(saveTimer); saveTimer=setTimeout(flush,document.hidden?0:SAVE_DELAY); }
async function flush(){
  if(saving||!DB) return; saving=true; dirty=false; clearTimeout(saveTimer);
  const again=ms=>{ dirty=true; saving=false; clearTimeout(saveTimer); saveTimer=setTimeout(flush,ms); };
  const now=JSON.stringify(DB);
  try{
    if(now!==BASE){
      const text=JSON.stringify(DB,null,2), r=await github(FILE_URL,putOptions(text,SHA));
      if(r.status===409||r.status===422||(r.status===404&&SHA)){      // GitHub has something newer than this window
        const got=await load();
        if(!got) SHA="";
        else if(got.sha===SHA||outdated(got)){ again(2000); return; }
        else{
          const theirs=readKitchen(got.text); if(!theirs) throw new Trouble("damaged");
          if(got.sha===await shaOf(text)){ BASE=now; }                // it did save, but the answer never arrived
          else{ const before=JSON.parse(BASE||"{}"); BASE=JSON.stringify(theirs); DB=merge(before,DB,theirs); render(); }
          SHA=got.sha; ETAG=got.etag; keepCopy(); holdChanges();
        }
        saving=false; flush(); return; }
      if(!r.ok) throw await troubleWith(r);
      let sha=""; try{ sha=(await r.json()).content.sha; }catch(e){ sha=await shaOf(text); }
      oldSha=SHA; oldUntil=Date.now()+60000; SHA=sha; ETAG=""; BASE=now; keepCopy(); }
  }catch(e){ const kind=e.kind||"busy"; showTrouble(kind,true); again(kind==="offline"?5000:30000); return; }
  saving=false; showTrouble("");
  if(savedMsg){ toast(savedMsg); savedMsg=""; }
  if(dirty){ holdChanges(); flush(); } else localStorage.removeItem(WAITING+WIN_ID);
}
/* A closing window can't finish a save, so the service worker sends it. If something newer is on
   GitHub it's refused there, and the changes wait in this browser for the next time. */
window.addEventListener("pagehide",()=>{ const sw=navigator.serviceWorker&&navigator.serviceWorker.controller;
  if(!DB||!(dirty||saving)||!sw) return;
  const o=putOptions(JSON.stringify(DB,null,2),SHA); sw.postMessage({url:FILE_URL,options:{...o,headers:{...o.headers,Accept:"application/vnd.github+json",Authorization:"Bearer "+KEY}}}); });
/* Only asks before closing if the browser couldn't keep the changes itself. */
window.addEventListener("beforeunload",e=>{ if((dirty||saving)&&!held){ e.preventDefault(); e.returnValue=""; } });

/* When you come back to the app (or it sits open), pick up changes made on the other device.
   When you leave, save anything still waiting. */
function anythingOpen(){ return $("#scrim").classList.contains("show")||$("#confirm").classList.contains("show"); }
let checking=false;
async function refreshIfStale(){
  if(checking) return;
  const busy=()=>!started||dirty||saving||anythingOpen();
  if(busy()) return;
  if(shownDay!==today()) render();     // left open overnight: "expires in 3 days" is out of date
  checking=true;
  try{ const got=await load(true);
    if(busy()) return;                 // changed or opened here while it loaded: saving will merge the two
    showTrouble("");
    if(!got||got==="same") return;
    if(got.sha===SHA){ ETAG=got.etag; return; }
    if(outdated(got)) return;
    adopt(got); render();
  }catch(e){ if(!busy()) showTrouble(e.kind||"busy",false); }
  finally{ checking=false; }
}
document.addEventListener("visibilitychange",()=>{ if(document.hidden){ savePlace(); if(dirty) flush(); } else comeBack(); });
window.addEventListener("focus",comeBack);
window.addEventListener("online",comeBack);
window.addEventListener("storage",e=>{ if(e.key==="minkitchen-saved") refreshIfStale(); });    // another window here saved
function comeBack(){ if(dirty) flush(); else refreshIfStale(); if(Date.now()-versionAt>600000) checkVersion(); }

/* Reloads the page when a newer MinKitchen is out, unless something is going on. */
let version="", versionAt=0;
async function checkVersion(){
  versionAt=Date.now();
  try{ const tags=await Promise.all(["./","Kitchen.js","Kitchen.css"].map(async f=>{ const r=await fetch(f,{method:"HEAD",cache:"no-cache"}); if(!r.ok) throw 0; return r.headers.get("ETag"); }));
    if(!version) version=tags.join();
    else if(version!==tags.join()&&!dirty&&!saving&&!anythingOpen()&&!TMR.total) location.reload();
  }catch(e){}
}

/* ---- messages that stay on screen ---- */
function showTrouble(kind,unsaved){
  const bar=$("#saveBar"), keep=held?"Your changes are kept on this device and will save by themselves.":"Your changes aren\u2019t saved yet, so keep this window open.", wait=held?"Your changes are kept on this device until you enter a new one.":keep;
  const text={offline:unsaved?"No internet. "+keep:"No internet. This is your kitchen from the last time it loaded.",
    busy:"GitHub isn\u2019t answering. "+(unsaved?keep:"This is your kitchen from the last time it loaded."),
    damaged:"The kitchen file on GitHub can\u2019t be read. "+(unsaved?keep:""),
    key:"The access key isn\u2019t working. "+(unsaved?wait:""), access:"The access key can\u2019t open your kitchen. "+(unsaved?wait:"")}[kind]||"";
  if(bar.dataset.text===text) return;
  bar.dataset.text=text; bar.hidden=!text; bar.innerHTML=text?`<span>${text}</span>`+(kind==="key"||kind==="access"?`<button class="linkbtn" onclick="showConnect()">Enter a new key</button>`:""):"";
}
function showNote(text){
  const n=document.createElement("div"); n.className="note"; n.innerHTML=`<span>${esc(text)}</span><button class="linkbtn">OK</button>`;
  n.lastChild.onclick=()=>n.remove(); $("#notes").append(n);
}

/* ---- setting up ---- */
function showCover(html){ const c=document.getElementById("cover"); c.innerHTML=`<div class="box">${art("pot")}${html}</div>`; c.style.display=""; }
function showConnError(damaged){
  showCover(damaged ? `<h2>Your kitchen couldn\u2019t be read</h2>
    <p>The file on GitHub looks damaged. Every earlier save is still there: open <a href="https://github.com/${REPO}/commits/main/kitchen_data.json" target="_blank" rel="noopener">its history</a>.</p>
    <div class="btnrow"><button class="btn primary" onclick="location.reload()">Try again</button></div>`
  : `<h2>Can\u2019t reach your kitchen</h2>
    <p>Check your internet connection, then try again.</p>
    <div class="btnrow"><button class="btn primary" onclick="location.reload()">Try again</button></div>`);
}
const KEY_TROUBLE={key:"GitHub didn\u2019t accept that key. Check that you copied all of it.",
  access:"That key can\u2019t open MinKitchen-Data. Pick that repository in step 2.", offline:"GitHub can\u2019t be reached. Check your internet connection.", busy:"GitHub isn\u2019t answering. Try again in a minute."};
function showConnect(kind){
  showCover(`<h2>Connect your kitchen</h2>
    <p class="onphone">On your phone, it\u2019s easier to scan a code: open MinKitchen on your PC, then its menu, then <b>Set up phone</b>.</p>
    <ol>
      <li>Open <a href="${NEW_KEY_URL}" target="_blank" rel="noopener">GitHub\u2019s new key page</a>.</li>
      <li>Under <b>Repository access</b>, choose <b>Only select repositories</b> and pick <b>MinKitchen-Data</b>.</li>
      <li>Click <b>Generate token</b>, then copy the key.</li>
      <li>Paste it here.</li>
    </ol>
    <form id="keyForm" class="field"><label for="keyInput">Access key</label><input id="keyInput" type="password" autocomplete="off" spellcheck="false">
      <p id="keyMsg" role="alert">${esc(KEY_TROUBLE[kind]||"")}</p>
      <div class="btnrow">${started?`<button type="button" class="btn ghost" onclick="this.closest('#cover').style.display='none'">Cancel</button>`:""}<button class="btn primary">Connect</button></div></form>`);
  $("#keyForm").onsubmit=async e=>{ e.preventDefault();
    const typed=$("#keyInput").value.trim(), before=KEY, b=$("#keyForm .primary"), msg=$("#keyMsg");
    if(!/^\w+$/.test(typed)){ msg.textContent=typed?KEY_TROUBLE.key:"Paste your access key first."; return; }
    b.disabled=true; msg.textContent=""; KEY=typed;
    try{ await load(); localStorage.setItem("minkitchen-key",KEY); location.reload(); }
    catch(err){ KEY=before; msg.textContent=KEY_TROUBLE[err.kind]||KEY_TROUBLE.busy; b.disabled=false; } };
}
function showImport(){
  showCover(`<h2>Bring in your kitchen</h2>
    <p>Choose <b>kitchen_data.json</b> from your MinKitchen folder.</p>
    <p id="keyMsg" role="alert"></p>
    <div class="btnrow"><button class="btn ghost" onclick="firstSave(JSON.stringify({prepped:[],inventory:[],recipes:[]}))">Start empty</button><button class="btn primary" onclick="$('#fileInput').click()">Choose file</button></div>`);
}
/* Saves the first kitchen exactly as it is in the file, so the original stays in GitHub's history. */
async function firstSave(text){
  const msg=$("#keyMsg"), buttons=document.querySelectorAll("#cover .btn");
  if(!readKitchen(text)){ msg.textContent="That file isn\u2019t a MinKitchen kitchen."; return; }
  buttons.forEach(b=>b.disabled=true); msg.textContent="Saving\u2026";
  try{
    const r=await github(FILE_URL,putOptions(text,"")), want=await shaOf(text);
    if(r.status===409||r.status===422){ location.reload(); return; }          // another device just did this
    if(!r.ok) throw await troubleWith(r);
    if((await r.json()).content.sha!==want) throw new Trouble("busy");
    adopt({text,sha:want,etag:""}); start();
    const n=(k,one,many)=>DB[k].length+" "+(DB[k].length===1?one:many);
    if(DB.prepped.length+DB.inventory.length+DB.recipes.length) openSheet(`<h3>Your kitchen is saved</h3>
      <p>${n("prepped","prepped meal","prepped meals")}, ${n("inventory","inventory item","inventory items")}, and ${n("recipes","recipe","recipes")} came in from your file.</p>
      <div class="btnrow"><button class="btn primary" onclick="closeSheet()">Got it</button></div>`);
  }catch(e){ msg.textContent=e.kind==="access"?"This key can\u2019t save. Make a new one with Contents set to Read and write.":KEY_TROUBLE[e.kind]||"That didn\u2019t work. Try again."; buttons.forEach(b=>b.disabled=false); }
}
/* A code with the address and this device's key, for the phone's camera. */
function showPhoneSetup(){
  const show=()=>{ const q=qrcode(0,"M"); q.addData("https://ydnim.github.io/MinKitchen/#key="+KEY); q.make();
    openSheet(`<h3>Set up phone</h3><div class="qr">${q.createSvgTag({cellSize:4,margin:16,scalable:true})}</div>
      <p>Point your phone\u2019s camera at this code and open the link. It holds your access key, so don\u2019t share a picture of it.</p>
      <div class="btnrow"><button class="btn primary" onclick="closeSheet()">Done</button></div>`); };
  if(window.qrcode){ show(); return; }
  const s=document.createElement("script"); s.src="QR Code.js"; s.onload=show; s.onerror=()=>toast("The code couldn\u2019t load. Check your internet connection."); document.head.append(s);
}
function uid(){ return Date.now().toString(36)+Math.random().toString(36).slice(2,7); }

/* ============================ HELPERS ============================ */
const $=(s,r=document)=>r.querySelector(s);
const norm=s=>(s||"").toString().trim().toLowerCase();
const num=v=>{ const n=parseFloat(v); return isNaN(n)?0:n; };
const PLURAL={cup:"cups",can:"cans",jar:"jars",bag:"bags",box:"boxes",bunch:"bunches",package:"packages",bottle:"bottles"};
/* "2 lb", "1 can", "3 cans", and "3" (not "3 count") */
function amountStr(n,unit){ const u=normUnit(unit), word=PLURAL[u]?(num(n)>1||num(n)===0?PLURAL[u]:u):unit&&unit!=="count"?unit:""; return fmtQty(n)+(word?" "+word:""); }
const qtyStr=i=>amountStr(i.qty,i.unit);
/* The same for a recipe's own words, so "2 can" and a halved "1 cans" read right. */
function tidyAmount(s){ const m=(s||"").match(/^(.*\d)\s+([a-z]+)$/i), n=m&&parseAmt(m[1].split(/-|\u2013|to/).pop()); if(!n||n.n==null||!(PLURAL[normUnit(m[2])]||m[2]==="count")) return s;
  return m[1]+amountStr(n.n,m[2]).replace(/^[\d.]+/,""); }
function servStr(n){ n=num(n); return fmtQty(n)+" "+(n===1?"serving":"servings"); }
function daysUntil(dateStr){ if(!dateStr) return null; const d=new Date(dateStr+"T00:00:00"); if(isNaN(d)) return null;
  const t=new Date(); t.setHours(0,0,0,0); return Math.round((d-t)/86400000); }
const SOON_DAYS=7; // "use soon" = expires within this many days
function freshness(bestBy){ const dd=daysUntil(bestBy); if(dd===null) return null;
  if(dd<0) return {t:"EXPIRED",c:"out"}; if(dd<=SOON_DAYS) return {t:"USE SOON",c:"low"}; return {t:"FRESH",c:"ok"}; }
function isExpired(item){ if(!item) return false; const dd=daysUntil(item.bestBy); return dd!=null && dd<0; }
function partExpired(p){ if(!p||!p.name||!p.name.trim()) return false; if(ALWAYS_OK.has(norm(p.name))) return false; return isExpired(invByName(p.name)); }
function restockStatus(i){ const ls=levelStatus(i); if(ls.t==="OUT") return {t:"OUT",c:"out"}; if(isExpired(i)) return {t:"EXPIRED",c:"out"}; if(ls.t==="LOW") return {t:"LOW",c:"low"}; return {t:"OK",c:"ok"}; }
/* Automatic low/out level. Threshold is 25% of the amount you started with
   (the amount bought / batch made). A manual alertAt still wins if one exists. */
function levelStatus(item){
  const isPrep = ('servings' in item);
  const cur  = num(isPrep ? item.servings : item.qty);
  const base = num(isPrep ? item.startServings : item.startQty) || cur;
  const manual = num(item.alertAt);
  const thr = manual>0 ? manual : base*0.25;
  if(cur<=0) return {t:"OUT",c:"out"};
  if(cur<=thr) return {t:"LOW",c:"low"};
  return {t:"OK",c:"ok"};
}
/* Guess an inventory category from the item name (user can override). */
function guessCategory(name){
  const n=norm(name); const has=(...ws)=>ws.some(w=>n.includes(w));
  const word=(...ws)=>ws.some(w=>new RegExp("(^|[^a-z])"+w+"s?([^a-z]|$)").test(n));   // whole words: "tea" isn't in "steak"
  if(has("lemon juice","lime juice")) return "Sauce/Condiment";
  if(has("butternut","sugar snap","eggplant","bell pepper","cherry tomato","grape tomato") || has("green bean","string bean","bean sprout")&&!has("canned","can of")) return "Vegetable";
  if(has("donut","doughnut","popcorn","jelly bean","licorice","candy")) return "Other";
  if(has("almond milk","cashew milk","half and half","half & half")) return "Dairy";
  if(has("cream of tartar")) return "Baking";
  if(word("soup")) return "Canned & Jarred";
  if(has("noodle") || word("bun","bagel","naan","pita")) return "Grain/Starch";
  if(/ oil$/.test(n)&&!/ in .*oil$/.test(n)) return "Oils & Fats";
  if(has("ice cream","popsicle")) return "Frozen";
  if(word("coffee","tea")) return "Beverage";
  if(has("yogurt")) return "Dairy";
  if(has("peanut butter","almond butter","cashew","almond","peanut","walnut","pecan","pistachio","flaxseed","flax","chia","sesame seed","sunflower seed","pumpkin seed","hemp seed","pine nut","nuts","seeds")) return "Nuts & Seeds";
  if(has("ghee","olive oil","avocado oil","vegetable oil","canola","sesame oil","coconut oil","cooking spray"," pam","pam ","lard","shortening","margarine")) return "Oils & Fats";
  if(has("butter") && !has("buttermilk","peanut","almond")) return "Oils & Fats";
  if(has("flour","sugar","baking soda","baking powder","corn starch","cornstarch","yeast","cocoa powder","vanilla","molasses","powdered","icing","sprinkles","food coloring","milk powder","condensed milk","chocolate chip","brown sugar")) return "Baking";
  if(has("ground ginger","garlic powder","onion powder","ginger powder","pepper flakes","chili flakes","chilli flakes","salt","black pepper","peppercorn","cumin","paprika","turmeric","coriander","masala","curry powder","chili powder","cinnamon","oregano","basil","thyme","rosemary","bay leaf","fenugreek","cardamom","clove","nutmeg","garam","seasoning","spice","dried ")) return "Herbs & Spices";
  if(has("canned","can of","jar of","crushed tomato","tomato paste","tomato sauce","beans","chickpea","coconut milk","broth","stock","kimchi","olives","pickle")) return "Canned & Jarred";
  if(has("sauce","ketchup","mustard","mayo","mayonnaise","sriracha","aioli","soy sauce","fish sauce","worcestershire","vinegar","salsa","dressing","hoisin","teriyaki","gochujang","relish","syrup","tahini")) return "Sauce/Condiment";
  if(has("milk","cheese","cream","paneer","kefir")) return "Dairy";
  if(has("cocoa","chocolate")) return "Baking";
  if(has("chicken","beef","pork","turkey","lamb","bacon","sausage","tofu","tempeh","salmon","tuna","shrimp","seitan","steak","ground ") || word("ham") || /(^|[^a-z])eggs?([^a-z]|$)/.test(n)) return "Protein";
  if(has("frozen")) return "Frozen";
  if(has("juice","soda","shake","kombucha","lemonade","sparkling") || word("cola","beer","wine")) return "Beverage";
  if(has("rice","pasta","noodle","quinoa","bread","oats","oatmeal","tortilla","couscous","barley","cereal","cracker","potato")) return "Grain/Starch";
  if(has("apple","banana","berry","berries","grape","orange","mango","lemon","lime","peach","pear","melon","pineapple","fruit","avocado","kiwi","cherries") || word("plum","date","fig")) return "Fruit";
  if(has("onion","pepper","carrot","zucchini","broccoli","spinach","lettuce","tomato","cucumber","garlic","ginger","celery","mushroom","cabbage","kale","cauliflower","corn","peas","sprout","veggie","vegetable","squash","pumpkin","asparagus","radish") || word("beet")) return "Vegetable";
  return "";
}
function guessLocation(cat,name){
  const n=norm(name);
  if(/frozen|ice cream|popsicle/.test(n)) return "Freezer";
  switch(cat){
    case "Frozen": return "Freezer";
    case "Dairy": case "Beverage": return "Fridge";
    case "Protein": return /ground|frozen|nugget/.test(n)?"Freezer":"Fridge";
    case "Vegetable": return /onion|potato|garlic|shallot|squash|ginger/.test(n)?"Pantry":"Fridge";
    case "Fruit": return /banana|apple/.test(n)?"Pantry":"Fridge";
    case "Sauce/Condiment": return "Fridge";
    case "Baking": case "Grain/Starch": case "Oils & Fats": case "Canned & Jarred":
    case "Herbs & Spices": case "Nuts & Seeds": return "Pantry";
    default: return "";
  }
}
function onIngName(v){
  const cat=document.getElementById("i_cat"), loc=document.getElementById("i_loc");
  const g=guessCategory(v);
  if(cat && !cat.dataset.userset && g){ cat.value=g; if(cat.__setLabel) cat.__setLabel(); }
  if(loc && !loc.dataset.userset){ const lg=guessLocation((cat?cat.value:g)||g, v); if(lg){ loc.value=lg; if(loc.__setLabel) loc.__setLabel(); } }
  updateConvHint();
}
function updateConvHint(){
  const el=document.getElementById("c_hint"); if(!el) return;
  const name=((document.getElementById("i_name")||{}).value||"").trim();
  const d=autoDensity(name);
  if(d) el.innerHTML="Auto: ~"+Math.round(d*236.588)+" g/cup";
  else el.innerHTML="";
}
function amtHint(){ const el=document.getElementById("i_amthint"); if(!el) return;
  const u=(document.getElementById("i_unit")||{}).value||"";
  document.querySelectorAll("#packList .unitghost").forEach(function(g){ g.textContent=u; });
  let sum=0, lines=0, multi=false;
  document.querySelectorAll("#packList .packrow").forEach(function(row){ const sz=num((row.querySelector(".pk-size")||{}).value), c=num((row.querySelector(".pk-count")||{}).value)||1; if(sz>0){ sum+=sz*c; lines++; if(c>1) multi=true; } });
  el.textContent=(sum>0 && (lines>1||multi))?"= "+amountStr(sum,u)+" total":"";
}
/* Parse a recipe amount like "1.5 rice-cups" or "2 lb" into {n, unit}. */
const UNI_FRAC={"\u00bd":"1/2","\u00bc":"1/4","\u00be":"3/4","\u2153":"1/3","\u2154":"2/3","\u215b":"1/8","\u215c":"3/8","\u215d":"5/8","\u215e":"7/8","\u2155":"1/5","\u2156":"2/5","\u2157":"3/5","\u2158":"4/5","\u2159":"1/6","\u215a":"5/6"};
const AMOUNT=/^\s*(\d+\s+\d+\/\d+|\d+\/\d+|\d+(?:[.,]\d+)?)/;
/* "2", "1.5", "1/2" or "1 1/2" as a number. */
function readNum(t){ const v=t.trim().replace(",",".").split(/\s+/).reduce((sum,x)=>{ const [a,b]=x.split("/"); return sum+(b?parseFloat(a)/parseFloat(b):parseFloat(a)); },0); return isFinite(v)?v:null; }
function plainFractions(s){ return String(s).replace(/(\d),(\d{3})(?!\d)/g,"$1$2").replace(/[\u00bc-\u00be\u2153-\u215e]/g,c=>" "+UNI_FRAC[c]+" ").replace(/\s+/g," ").trim(); }
function parseAmt(s){ if(!s) return null; const t=plainFractions(s), m=t.match(AMOUNT); if(!m) return null;
  return {n:readNum(m[1]), unit:t.slice(m[0].length).trim().toLowerCase()}; }
function normUnit(u){ u=(u||"").toLowerCase().trim(); if(/^fl\.?\s*oz|fluid ounce/.test(u)) return "floz"; u=u.replace(/(x|ch)es$/,"$1").replace(/s$/,""); const map={liter:"l",litre:"l",kilogram:"kg",kilo:"kg",each:"count",piece:"count",whole:"count",tablespoon:"tbsp",teaspoon:"tsp",pound:"lb",lbs:"lb",ounce:"oz",gram:"g",gramme:"g",milliliter:"ml",millilitre:"ml"}; return map[u]||u; }
/* How much to subtract from inventory when this recipe is cooked. */
function deductGuess(recipeAmt, inv){
  const p=parseAmt(recipeAmt);
  if(!p||p.n==null) return 1;                          // no amount given -> assume 1 of the item's unit
  const ru=(p.unit&&p.unit.trim())?p.unit:inv.unit;    // no recipe unit -> use inventory's unit
  let v=convertFor(p.n, ru, inv.unit, inv);
  if(v==null){                                         // volume<->weight but no density known: rough estimate (user can adjust)
    const A=toBase(p.n, ru), B=toBase(1, inv.unit||"");
    if(A.dim==="v"&&B.dim==="w") v=(A.v*0.5)/B.v;
    else if(A.dim==="w"&&B.dim==="v") v=(A.v/0.5)/B.v;
  }
  return v==null?0:Math.round(v*1e5)/1e5;
}
function esc(s){ return (s==null?"":s).toString().replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
/* Amounts used can be tiny (1 tsp of a spice kept in lb), so small ones show two real digits. */
function fmtUse(q){ const n=num(q); return n>0&&n<0.1?parseFloat(n.toPrecision(2)):fmtQty(n); }
function fmtQty(q){ const n=num(q); return Number.isInteger(n)?n:parseFloat(n.toFixed(2)); }
function fmtDate(iso){ if(!iso) return ""; const d=new Date(iso+"T00:00:00"); if(isNaN(d)) return iso; return d.toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"}); }
/* Scale a free-text amount ("1.5 rice-cups", "2 tbsp", "1 1/2 cup") by a factor. */
function scaleAmount(s,f){
  if(!s || f===1) return s;
  s=plainFractions(s);
  const m=s.match(AMOUNT), n=m?readNum(m[1]):null;
  if(n==null) return s;
  const times=v=>String(Math.round(v*f*100)/100);
  let rest=s.slice(m[0].length);
  const range=rest.match(/^(\s*(?:-|\u2013|to)\s*)(\d.*)$/), top=range&&range[2].match(AMOUNT);   // "2-3 cups": scale both ends
  if(top&&readNum(top[1])!=null) rest=range[1]+times(readNum(top[1]))+range[2].slice(top[0].length);
  return times(n)+rest;
}
/* The inventory item for an ingredient. With several of the same name (an old empty milk and
   a new one), it's the one in stock that expires first. */
function invByName(name){ const k=norm(name), all=DB.inventory.filter(i=>norm(i.name)===k);
  if(all.length<2) return all[0];
  const left=i=>daysUntil(i.bestBy)??1e9;
  return all.filter(i=>num(i.qty)>0&&!isExpired(i)).sort((a,b)=>left(a)-left(b))[0]||all[0]; }
/* Display an ingredient amount, scaled; if it's a bare number, borrow the unit from inventory. */
function showAmount(a,factor){
  if(!a.amount || !a.amount.trim()) return "";
  let s=scaleAmount(a.amount,factor);
  const p=parseAmt(a.amount);
  if(p && p.n!=null && !(p.unit && p.unit.trim())){ const inv=invByName(a.name); if(inv && inv.unit) s=s+" "+inv.unit; }
  return tidyAmount(s);
}
/* convert a qty+unit to a comparable base; weights->grams, volumes->ml, else keyed by the unit itself */
function toBase(q,unit){
  const u=normUnit(unit);
  const W={g:1,kg:1000,oz:28.3495,lb:453.592};
  const V={ml:1,l:1000,tsp:4.92892,tbsp:14.7868,cup:236.588,floz:29.5735};
  if(W[u]!=null) return {dim:"w",v:q*W[u]};
  if(V[u]!=null) return {dim:"v",v:q*V[u]};
  return {dim:"u:"+(u==="count"?"":u),v:q};   // discrete/unknown unit: only comparable to the same unit (no unit means a count)
}
/* Convert quantity q from fromU into toU for a given inventory item. Same kind of unit: direct.
   Otherwise the item's own Conversion (rice: 1 cup = 205 g, chickpeas: 1 can = 15 oz), then the
   built-in weight per cup for volume<->weight. Null if none of those fit. */
function convertFor(q, fromU, toU, inv){
  const A=toBase(q,fromU), B=toBase(1,toU);
  if(A.dim===B.dim) return A.v/B.v;
  const c=inv&&inv.conv;
  if(c){
    const X=toBase(num(c.an),c.au), Y=toBase(num(c.bn),c.bu);
    if(X.v>0&&Y.v>0){
      if(A.dim===X.dim&&B.dim===Y.dim) return A.v/X.v*Y.v/B.v;
      if(A.dim===Y.dim&&B.dim===X.dim) return A.v/Y.v*X.v/B.v;
    }
  }
  const d=autoDensity(inv&&inv.name); if(d==null) return null;
  if(A.dim==="v"&&B.dim==="w") return (A.v*d)/B.v;
  if(A.dim==="w"&&B.dim==="v") return (A.v/d)/B.v;
  return null;
}
/* Approx macros per 100g [kcal, protein, carb, fat] for common ingredients (longest name match). */
const NUTR=[
 ["chicken breast",165,31,0,3.6,0,0,1,74],["chicken thigh",209,26,0,11,0,0,3,86],["ground chicken",170,20,0,10,0,0,2.8,70],["chicken",190,27,0,8,0,0,2.3,75],
 ["ground beef",250,26,0,15,0,0,6,75],["beef",250,26,0,17,0,0,7,72],["ground pork",263,17,0,21,0,0,8,60],["pork",242,27,0,14,0,0,5,62],
 ["ground turkey",200,27,0,10,0,0,2.7,70],["turkey",189,29,0,7,0,0,2,70],["bacon",541,37,1.4,42,0,0,14,1717],["sausage",300,18,2,25,0,1,9,800],
 ["salmon",208,20,0,13,0,0,3,59],["tuna",132,28,0,1,0,0,0.3,45],["shrimp",99,24,0.2,0.3,0,0,0.1,111],["fish",140,20,0,6,0,0,1.5,60],
 ["tofu",76,8,1.9,4.8,0.9,0.6,0.7,7],["paneer",265,18,1.2,21,0,1.2,13,18],["egg",155,13,1.1,11,0,1.1,3.3,124],["eggplant",25,1,6,0.2,3,3.5,0,2],
 ["chicken broth",6,0.6,0.4,0.2,0,0.2,0.1,350],["chicken stock",15,2,1.2,0.5,0,0.5,0.1,300],["beef broth",7,1.1,0.1,0.2,0,0,0.1,350],["beef stock",13,2,1,0.4,0,0.5,0.1,300],["vegetable broth",5,0.2,1,0.1,0,0.5,0,300],["vegetable stock",5,0.2,1,0.1,0,0.5,0,300],["bone broth",15,3,0.2,0.2,0,0,0.1,150],["broth",6,0.6,0.5,0.2,0,0.2,0.1,350],["stock",12,1.5,1,0.4,0,0.5,0.1,300],
 ["red lentils",352,24,63,1,11,2,0.1,6],["lentils",352,24,63,1,11,2,0.1,6],["dal",352,24,63,1,11,2,0.1,6],["green beans",31,1.8,7,0.2,2.7,3.3,0.1,6],["butternut squash",45,1,12,0.1,2,2.2,0,4],["chickpeas",378,20,63,6,12,11,0.6,24],["chana",378,20,63,6,12,11,0.6,24],["black beans",341,21,63,1.4,15,2,0.1,5],["beans",333,21,60,1.2,15,2,0.1,5],
 ["basmati rice",356,7,79,0.9,1.3,0.1,0.2,5],["jasmine rice",356,7,80,0.6,1.3,0.1,0.2,5],["brown rice",362,7,76,2.7,3.5,0.7,0.5,5],["rice",358,7,79,0.9,1.3,0.1,0.2,5],
 ["pasta",371,13,75,1.5,3,2.7,0.3,6],["noodles",360,12,72,2,3,1,0.4,6],["bread",265,9,49,3.2,2.7,5,0.7,491],["all-purpose flour",364,10,76,1,2.7,0.3,0.2,2],["chickpea flour",387,22,58,7,11,3,0.7,64],["besan",387,22,58,7,11,3,0.7,64],["flour",364,10,76,1,2.7,0.3,0.2,2],
 ["rolled oats",389,17,66,7,10,1,1.2,2],["oats",389,17,66,7,10,1,1.2,2],["quinoa",368,14,64,6,7,0,0.7,5],["couscous",376,13,77,0.6,5,0,0.1,10],["cornmeal",370,7,79,1.7,7,0.6,0.2,35],["corn starch",381,0.3,91,0.1,1,0,0,9],["cornstarch",381,0.3,91,0.1,1,0,0,9],["breadcrumbs",395,13,72,5,4,6,1,700],["panko",370,12,73,3,3,3,0.5,600],["tortilla",310,8,52,8,3,1,2,600],
 ["butter",717,0.9,0.1,81,0,0.1,51,11],["ghee",900,0,0,100,0,0,62,0],["olive oil",884,0,0,100,0,0,14,2],["avocado oil",884,0,0,100,0,0,12,0],["coconut oil",862,0,0,100,0,0,87,0],["vegetable oil",884,0,0,100,0,0,15,0],["oil",884,0,0,100,0,0,14,0],
 ["heavy cream",340,2,3,36,0,3,23,38],["sour cream",198,2.4,4.6,19,0,3,12,40],["cream",340,2,3,36,0,3,23,38],["coconut milk",230,2.3,6,24,2,3,21,15],["whole milk",61,3.2,4.8,3.3,0,5,1.9,43],["milk",60,3.2,5,3.3,0,5,1.9,44],["yogurt",61,3.5,4.7,3.3,0,4.7,2,46],["cheese",402,25,1.3,33,0,0.5,21,621],
 ["onion",40,1.1,9,0.1,1.7,4.2,0,4],["garlic",149,6,33,0.5,2.1,1,0.1,17],["ginger",80,1.8,18,0.8,2,1.7,0.2,13],["tomato paste",82,4.3,19,0.5,2.9,12,0.1,59],["crushed tomatoes",32,1.6,7,0.3,1.9,4,0,130],["tomato",18,0.9,3.9,0.2,1.2,2.6,0,5],["carrot",41,0.9,10,0.2,2.8,4.7,0,69],["bell pepper",26,1,6,0.3,2.1,4.2,0.1,4],["peppers & onions",35,1,7,0.2,2,4,0,5],["pepper",26,1,6,0.3,2.1,4.2,0,4],["zucchini",17,1.2,3.1,0.3,1,2.5,0.1,8],["spinach",23,2.9,3.6,0.4,2.2,0.4,0.1,79],["mushroom",22,3.1,3.3,0.3,1,2,0,5],["broccoli",34,2.8,7,0.4,2.6,1.7,0,33],["cilantro",23,2,4,0.5,2.8,0.9,0,46],["parsley",36,3,6,0.8,3.3,0.9,0.1,56],["potato",77,2,17,0.1,2.2,0.8,0,6],
 ["sugar",387,0,100,0,0,100,0,1],["brown sugar",380,0,98,0,0,97,0,28],["powdered sugar",389,0,100,0,0,100,0,2],["honey",304,0.3,82,0,0.2,82,0,4],["maple syrup",260,0,67,0,0,60,0,12],
 ["buttermilk",40,3.3,4.8,0.9,0,4.8,0.5,105],["rice vinegar",18,0,0.9,0,0,0.4,0,5],["soy sauce",53,8,5,0.6,0.8,0.4,0,5493],["oyster sauce",51,2,11,0.3,0.3,9,0,2733],["fish sauce",35,5,4,0,0,4,0,7851],["sriracha",93,2,19,1,1,15,0,2124],["ketchup",101,1,27,0.1,0.3,22,0,907],["mayonnaise",680,1,0.6,75,0,0.6,11,635],["mayo",680,1,0.6,75,0,0.6,11,635],["vinegar",18,0,0.9,0,0,0.4,0,5],["lemon juice",22,0.4,6.9,0.2,0.3,2.5,0,1],["lime juice",25,0.4,8.4,0.1,0.4,1.7,0,1],
 ["japanese curry",470,6,45,29,3,12,14,2000],["curry paste",150,3,10,11,3,6,9,1500],["curry powder",325,14,56,14,33,3,2,52],["coconut water",19,0.7,3.7,0.2,1.1,2.6,0.2,105],["coconut",354,3.3,15,33,9,6,30,20],
 ["peanut butter",588,25,20,50,6,9,10,152],["almond flour",571,21,20,50,11,4,3.8,1],["cashews",553,18,30,44,3.3,6,8,12],["cashew",553,18,30,44,3.3,6,8,12],["flaxseed",534,18,29,42,27,1.5,3.7,30],
 ["baking soda",0,0,0,0,0,0,0,27360],["baking powder",53,0,28,0,0.2,0,0,10600],["salt",0,0,0,0,0,0,0,38758],["water",0,0,0,0,0,0,0,0],["msg",0,0,0,0,0,0,0,12000],["vanilla",288,0.1,13,0.1,0,13,0,9],
 ["cocoa",228,20,58,14,37,1.8,8,21],
 ["garam masala",350,13,50,13,25,3,2,60],["kasuri methi",323,23,58,6,25,0,1,67],["methi",323,23,58,6,25,0,1,67],["fenugreek",323,23,58,6,25,0,1,67],
 ["kashmiri chili",300,12,55,15,35,10,2,35],["red chili",300,12,55,15,35,10,2,35],["chilli",300,12,55,15,35,10,2,35],["chili powder",282,13,50,14,35,7,2,900],["cayenne",318,12,57,17,27,10,3,30],
 ["ground cumin",375,18,44,22,11,2,1.5,168],["cumin",375,18,44,22,11,2,1.5,168],["ground coriander",298,12,55,18,42,0,1,35],["coriander",298,12,55,18,42,0,1,35],
 ["turmeric",312,10,67,3,22,3,1,27],["paprika",282,14,54,13,35,10,2,68],["cinnamon",247,4,81,1.2,53,2,0.3,10],["cardamom",311,11,68,7,28,0,1,18],
 ["cloves",274,6,66,13,34,2,4,277],["clove",274,6,66,13,34,2,4,277],["mustard seed",508,26,28,36,12,7,2,13],["mustard",508,26,28,36,12,7,2,13],["fennel",345,16,52,15,40,0,1,88],
 ["black pepper",251,10,64,3,25,0,1,20],["peppercorn",251,10,64,3,25,0,1,20],["nutmeg",525,6,49,36,21,28,25,16],["bay leaf",313,8,75,8,26,0,2,23],["asafoetida",297,4,68,1,4,0,0,50],["hing",297,4,68,1,4,0,0,50],["curry leaves",108,6,19,1,6,0,0,50],["ground ginger",335,9,72,4,14,3,2,27]
];
function nutrFor(name){ const best=bestRow(NUTR,name);
  if(best) return {kcal:best[1],p:best[2],c:best[3],f:best[4],fiber:best[5],sugar:best[6],satfat:best[7],sodium:best[8]};
  return null; }
/* per-item grams for common countable ingredients */
const PERCOUNT=[["chicken breast",170],["chicken thigh",90],["egg",50],["onion",110],["garlic clove",5],["clove",5],["garlic",5],["tomato",120],["potato",170],["carrot",60],["lemon",100],["lime",67],["banana",118],["apple",180],["bell pepper",120],["pepper",120],["jalapeno",15],["chili",15],["green onion",15],["scallion",15],["mushroom",18],["zucchini",200],["cucumber",300],["avocado",150],["slice",30],["shallot",40],["celery stalk",40],["celery",40],["sweet potato",130],["red onion",110],["orange",130],["cherry tomato",17],["egg white",33],["egg yolk",17],["bacon",15],["sausage",40],["tortilla",30],["corn",100],["leek",90],["eggplant",250],["radish",5],["drumstick",90],["chicken wing",30],["strawberry",12],["date",8],["olive",4],["serrano",6],["thai chili",5],["kiwi",75],["pear",180],["peach",150],["plum",65],["fig",50]];
function perCount(name){ const row=bestRow(PERCOUNT,name); return row?row[1]:null; }
function gramsOf(name,amount){
  const p=parseAmt(amount); if(!p||p.n==null) return null;
  const inv=invByName(name), unit=p.unit||(inv&&inv.unit)||"", A=toBase(p.n,unit);   // no unit: the inventory item's, as shown
  const g=convertFor(p.n,unit,"g",inv||{name}); if(g!=null) return g;
  if(A.dim==="v") return A.v;                                                        // unknown liquid: about like water
  const u=A.dim.slice(2); const CONT={can:400,jar:340,package:400,bag:400,box:400,bunch:80}; if(CONT[u]!=null) return p.n*CONT[u];
  const pc=perCount(name); return pc!=null?p.n*pc:null;
}
function recipeNutrition(r){
  const serv=Math.max(1, num(r.servings)||1);
  const lm=r.lastMade||null;
  let kcal=0,pr=0,cb=0,ft=0,fb=0,sg=0,sf=0,so=0,counted=0,total=0; const skipped=[];
  allReqs(r).forEach(q=>{
    if(q.noNut) return;                                    // excluded from nutrition (e.g. salt in drained boiling water)
    const rec = lm ? lm[reqLabel(q)] : null;
    if(q.optional){ if(!(rec && rec.used)) return; }        // optional counts only if last-made used it
    total++;
    const ai = (rec && rec.alt!=null && q.alts[rec.alt]) ? rec.alt : 0;   // the option you last made (else primary)
    const alt=q.alts[ai]||q.alts[0]; if(!alt) return; let any=false;
    alt.parts.forEach(part=>{ if(ALWAYS_OK.has(norm(part.name))){ any=true; return; } const g=gramsOf(part.name,part.amount); const m=nutrFor(part.name); if(g!=null&&m){ const k=g/100; kcal+=k*m.kcal; pr+=k*m.p; cb+=k*m.c; ft+=k*m.f; fb+=k*m.fiber; sg+=k*m.sugar; sf+=k*m.satfat; so+=k*m.sodium; any=true; } });
    if(any) counted++; else skipped.push(alt.parts.map(p=>p.name).filter(Boolean).join(" + "));
  });
  if(total===0) return null;
  return { kcal:kcal/serv, p:pr/serv, c:cb/serv, f:ft/serv, fiber:fb/serv, sugar:sg/serv, satfat:sf/serv, sodium:so/serv, counted, total, skipped, basedOnMade:!!lm };
}
/* Does inventory hold ENOUGH of this alt for the recipe? */
const ALWAYS_OK=new Set(["water","tap water","cold water","warm water","hot water","boiling water","boiled water","lukewarm water","filtered water","ice","ice cubes","ice water"]);
function partOK(p){
  if(!p.name||!p.name.trim()) return true;
  if(ALWAYS_OK.has(norm(p.name))) return true;
  const inv=invByName(p.name); if(!inv) return false;
  if(isExpired(inv)) return false;                          // expired ingredients don't count toward "can make"
  const have=num(inv.qty); if(have<=0) return false;
  const pa=parseAmt(p.amount);
  if(!pa || pa.n==null) return true;
  const ru=(pa.unit&&pa.unit.trim())?pa.unit:inv.unit;
  const need=convertFor(pa.n, ru, inv.unit, inv);
  if(need==null) return true;
  return have >= need - 1e-9;
}
/* If a part is present but short, returns what's on hand; else null */
function altShort(p){ const inv=invByName(p.name); if(!inv||num(inv.qty)<=0||isExpired(inv)) return null; return partOK(p)?null:{have:num(inv.qty),unit:inv.unit}; }
/* sections -> items (requirements) -> alts (OR) -> parts (AND).
   A requirement is satisfied if ANY alt is satisfied; an alt needs ALL its parts in stock. */
function altSat(alt){ const ps=(alt.parts||[]).filter(p=>p.name&&p.name.trim()); return ps.length>0 && ps.every(partOK); }
function allReqs(r){ const out=[]; (r.sections||[]).forEach(sec=>(sec.items||[]).forEach(it=>{ const alts=(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim())})).filter(a=>a.parts.length); if(alts.length) out.push({alts,section:sec.title||"",optional:!!it.optional,noNut:!!it.noNut}); })); return out; }
function allAltNames(r){ const s=new Set(); allReqs(r).forEach(q=>q.alts.forEach(a=>a.parts.forEach(p=>s.add(p.name)))); return [...s]; }
function reqLabel(q){ return q.alts.map(a=>a.parts.map(p=>p.name).join(" + ")).join(" or "); }
/* What to buy for a requirement. "Soy sauce + mirin" with soy sauce in stock is just "Mirin". */
function missingLabel(q,isOver){ if(q.alts.length>1) return reqLabel(q);
  const short=q.alts[0].parts.filter(p=>!partOK(p)||(isOver&&isOver(p))); return short.length?short.map(p=>p.name).join(" + "):reqLabel(q); }
function missingAmounts(r){ let n=0; allReqs(r).forEach(q=>q.alts.forEach(a=>a.parts.forEach(p=>{ if(p.name&&p.name.trim() && !(p.amount&&p.amount.trim())) n++; }))); return n; }
function reqHave(q){ return q.alts.some(altSat); }
function recipeStatus(rec){
  const all=allReqs(rec); const reqs=all.filter(q=>!q.optional);
  const groups={}; reqs.forEach(q=>{ const k=reqLabel(q); (groups[k]=groups[k]||[]).push(q); });
  const keys=Object.keys(groups);
  // Sum how much of each inventory item the whole recipe needs (across every use), then flag any that exceed stock.
  const demand={};
  reqs.forEach(q=>{ const alt=q.alts.find(a=>altSat(a)); if(!alt) return;           // uses the first in-stock option
    alt.parts.forEach(p=>{ if(ALWAYS_OK.has(norm(p.name))) return; const inv=invByName(p.name); if(!inv) return;
      const pa=parseAmt(p.amount); if(!pa||pa.n==null) return;                        // no amount -> can't total; skip
      const ru=(pa.unit&&pa.unit.trim())?pa.unit:inv.unit;
      const need=convertFor(pa.n, ru, inv.unit, inv); if(need==null) return;          // units not comparable -> skip
      demand[inv.id]=(demand[inv.id]||0)+need; }); });
  const over=new Set();
  for(const id in demand){ const inv=DB.inventory.find(x=>x.id===id); if(inv && demand[id] > num(inv.qty)+1e-9) over.add(id); }
  // An ingredient is missing if a use has no in-stock option, OR its total across the recipe exceeds what you have.
  const isOver=p=>{ const inv=invByName(p.name); return !!inv && over.has(inv.id); };
  const missing=keys.filter(k=>groups[k].some(q=>{ const alt=q.alts.find(a=>altSat(a)); return !alt || alt.parts.some(isOver); }))
    .map(k=>missingLabel(groups[k][0],isOver));
  return { need:keys.length, have:keys.length-missing.length, missing, makeable: all.length>0 && missing.length===0 };
}
/* Distinct ingredients a recipe uses (primary option of each entry, deduped, incl. optional). */
function recipeIngredientCount(r){ const set=new Set(); allReqs(r).forEach(q=>{ const a=q.alts[0]; if(a) a.parts.forEach(p=>{ if(p.name&&p.name.trim()) set.add(norm(p.name)); }); }); return set.size; }

/* ============================ STATE / ROUTER ============================ */
let TAB="prepped";
let search={inventory:"",recipes:"",prepped:"",restock:""};
let FILT={ inv:{cat:"All",loc:"All",sort:"name",dir:1}, prep:{cat:"All",loc:"All",sort:"amount",dir:1}, rec:{cat:"All",make:"All",sort:"make",dir:1}, restock:{loc:"All",status:"All",sort:"status",dir:1} };
function cmpN(x,y){ x=norm(x); y=norm(y); return x<y?-1:x>y?1:0; }
function cmpS(x,y){ return (x||"~~").localeCompare(y||"~~"); }
function ctl(id,opts,cur){ return `<select class="filter chevsel" id="${id}">${opts.map(o=>`<option value="${esc(o[0])}" ${(o[0]+"")===(cur+"")?"selected":""}${o[2]?` data-short="${o[2]}"`:""}>${esc(o[1])}</option>`).join("")}</select>`; }
function bindFilter(id,key,tab){ const el=$("#"+id); if(el) el.onchange=e=>{ FILT[tab][key]=e.target.value; render(); }; }
function bindSort(id,tab){ const el=$("#"+id); if(el) el.onchange=e=>{ FILT[tab].sort=e.target.value; FILT[tab].dir=1; render(); }; }
function flipDir(tab){ FILT[tab].dir*=-1; render(); }
function dirBtn(tab){ const d=FILT[tab].dir<0; return `<button class="dirbtn" title="${d?'Descending':'Ascending'} (tap to flip)" aria-label="${d?'Descending':'Ascending'} order" onclick="flipDir('${tab}')">${d?'\u2193':'\u2191'}</button>`; }

function initChrome(){
  $("#nav").innerHTML=NAV.map(([t,l,icon])=>`<button data-tab="${t}"><svg viewBox="0 0 24 24" aria-hidden="true">${icon}</svg><span>${l}</span></button>`).join("");
  $("#nav").querySelectorAll("button").forEach(b=>b.onclick=()=>{ TAB=b.dataset.tab; render(); window.scrollTo(0,0); });
  $("#homeBtn").onclick=()=>$("#nav button").click();   // the name goes to the first tab
  $("#menuBtn").innerHTML=ICONS.menu;
}
/* ---- keeping your place ----
   Android closes an app that's been in the background for a while, and MinKitchen also reloads
   itself for a new version. Either way it opens again where you were: the tab, searches, filters,
   scrolling, timer, and open recipe, jar, or form with what was typed. Closing the app fully ends that,
   and it opens on Prepped.
   A reload keeps the window's own storage, but Android can wipe that. So there's a second copy that
   isn't wiped, marked with this window's id. The id is also in the window's history, which comes
   back with a window Android closed, and is gone once you close the app yourself. */
const PLACE="minkitchen-place", CAME_BACK=(history.state||{}).place, PLACE_ID=CAME_BACK||WIN_ID;
function savePlace(){
  if(!started) return;
  const sheet=$("#sheet .sheet-scroll"), recipe=isOpen("#scrim")&&sheetRecipe?{...sheetRecipe,scroll:sheet.scrollTop}:null, item=isOpen("#scrim")?sheetItem:null;
  const form=isOpen("#scrim")&&sheetForm?{...sheetForm,scroll:sheet.scrollTop,...typedForm(sheetForm.kind)}:null;
  const {iv,...timer}=TMR;
  const text=JSON.stringify({id:PLACE_ID,tab:TAB,search,filters:FILT,scroll:window.scrollY,recipe,item,form,timer});
  try{ sessionStorage.setItem(PLACE,text); localStorage.setItem(PLACE,text); }catch(e){}
}
function restorePlace(){
  history.replaceState({...history.state,place:PLACE_ID},"");
  let p=null;
  try{ p=JSON.parse(sessionStorage.getItem(PLACE));
    if(!p){ p=JSON.parse(localStorage.getItem(PLACE)); if(!CAME_BACK||p.id!==CAME_BACK) p=null; } }catch(e){ p=null; }
  if(!p){ render(); return; }
  if(NAV.some(([t])=>t===p.tab)) TAB=p.tab;
  Object.assign(search,p.search); Object.keys(FILT).forEach(t=>Object.assign(FILT[t],p.filters&&p.filters[t]));
  render();
  const recipe=p.recipe&&DB.recipes.some(r=>r.id===p.recipe.id); if(recipe) openRecipe(p.recipe.id,p.recipe.servings);
  if(p.item) openItem(p.item);
  if(p.form) try{ reopenForm(p.form); }catch(e){ closeSheet(); }
  if(p.timer&&p.timer.total&&!onAndroid) resumeTimer(p.timer);
  const inSheet=recipe?p.recipe:p.form, sheet=$("#sheet .sheet-scroll"), scroll=()=>{ window.scrollTo(0,p.scroll); if(inSheet&&sheet) sheet.scrollTop=inSheet.scroll; };
  scroll();
  /* The fonts can arrive after this and change every height, so it scrolls again, unless you've started to. */
  let touched=false; ["pointerdown","wheel","keydown"].forEach(e=>window.addEventListener(e,()=>{ touched=true; },{once:true,passive:true}));
  document.fonts.ready.then(()=>{ if(!touched) scroll(); });
}
window.addEventListener("pagehide",savePlace);
/* What's typed in the open form: every box in order, plus what the form keeps outside its boxes. */
const formBoxes=()=>[...$("#sheet").querySelectorAll("input,select,textarea")];
function typedForm(kind){
  return {boxes:formBoxes().map(e=>({type:e.type,value:e.type==="checkbox"?e.checked:e.value,userset:e.dataset.userset})),
    rows:document.querySelectorAll("#packList .packrow").length,
    draft:kind==="cook"?cookDraft:kind==="recipe"?{...rDraft,sources:[...document.querySelectorAll("#srcList .src-in")].map(e=>e.value)}:null};
}
/* Opens the form as if it was just tapped, so leaving it still asks about changes, then fills it in.
   If its item was deleted elsewhere meanwhile, it opens as a new one. */
function reopenForm(f){
  const known=kind=>DB[kind].some(x=>x.id===f.id)?f.id:null;
  if(f.kind==="prep") editPrep(known("prepped"));
  else if(f.kind==="inv"){ editInv(known("inventory"));
    const list=$("#packList"); while(list.children.length>f.rows) list.lastElementChild.remove(); while(list.children.length<f.rows) addPackLine(); }
  else if(f.kind==="recipe"){ editRecipe(known("recipes")); rDraft=f.draft;
    const sheet=$("#sheet .sheet-scroll"); sheet.innerHTML=recipeForm(); enhanceSelects(sheet); }
  else { cookDraft=f.draft; renderCook(); }
  formBoxes().forEach((e,n)=>{ const was=f.boxes[n]; if(!was) return;
    if(e.type==="checkbox"){ e.checked=was.value; return; }
    if(e.type!==was.type&&e.matches(".altnum")) e.type=was.type;      // "2-3" needs a text box, "2" a number one
    e.value=was.value; if(was.userset) e.dataset.userset=was.userset; if(e.__setLabel) e.__setLabel(); });
  if(f.kind==="inv"){ updateConvHint(); amtHint(); }
}
/* Redrawing a list or a form replaces the button that was just used. This finds its new copy, so the
   keyboard can keep going from there. */
function focusMark(root){ const e=document.activeElement; if(!e||e===root||!root.contains(e)) return ()=>{};
  const list=e.nextElementSibling, id=e.id||(e.matches(".csel")&&list?list.id:""), click=e.getAttribute("onclick"), label=e.getAttribute("aria-label");
  return ()=>{ if(root.contains(document.activeElement)&&document.activeElement!==root) return;
    const all=[...root.querySelectorAll("button,input,select,textarea,[tabindex]")], el=id&&document.getElementById(id);
    const to=(el&&el.matches("select")?el.previousElementSibling:el)||click&&all.find(x=>x.getAttribute("onclick")===click)||root.id==="sheet"&&label&&all.find(x=>x.getAttribute("aria-label")===label);
    if(to&&root.contains(to)) to.focus({preventScroll:true}); }; }
let shownDay="";   // the day the freshness dates on screen were worked out for
function render(){
  const refocus=focusMark($("#view"));
  document.body.dataset.tab=TAB;
  shownDay=today();
  $("#nav").querySelectorAll("button").forEach(b=>{ const on=b.dataset.tab===TAB; b.classList.toggle("active",on); on?b.setAttribute("aria-current","page"):b.removeAttribute("aria-current"); });
  const add={prepped:"Add meal",inventory:"Add item",recipes:"Add recipe",restock:"Copy list"}[TAB];
  $("#fab").innerHTML=ICONS[TAB==="restock"?"copy":"plus"]+`<span>${add}</span>`; $("#fab").title=add; $("#fab").setAttribute("aria-label",add);
  ({prepped:renderPrepped, inventory:renderInventory, recipes:renderRecipes, restock:renderRestock}[TAB])($("#view"));
  enhanceSelects($("#view"));
  refocus();
}
const NO_MATCH=()=>empty("plate","Nothing matches","Try a different search or filter.");
function empty(iconName,title,sub){ return `<div class="empty">${art(iconName)}<div class="nm">${title}</div><div>${sub}</div></div>`; }
/* Puts a tab's new contents on screen. While you type in its search box, the box itself stays:
   replacing it on every letter breaks the phone keyboard's suggestions and drops the focus. */
function setView(v,html){
  const box=document.activeElement, tools=box&&box.matches(".search input")&&v.contains(box)?box.closest(".tools"):null;
  const fresh=document.createElement("div"); fresh.innerHTML=html;
  const freshTools=fresh.querySelector(".tools"), freshBox=freshTools&&freshTools.querySelector(".search input");
  if(!tools || !freshBox || freshBox.id!==box.id){ v.innerHTML=html; return; }
  const oldX=tools.querySelector(".clearx"), newX=freshTools.querySelector(".clearx");
  if(oldX) oldX.remove();
  if(newX) box.after(newX);
  [...v.children].forEach(x=>{ if(x!==tools) x.remove(); });
  let after=false;
  [...fresh.children].forEach(x=>{ if(x===freshTools) after=true; else if(after) v.append(x); else tools.before(x); });
}
function bindSearch(id,kind){ $("#"+id).oninput=e=>{ search[kind]=e.target.value; render(); }; }
/* True when a search or filter is hiding things, so an empty list doesn't mean there's nothing. */
function narrowed(kind,F){ return !!norm(search[kind])||["cat","loc","make","status"].some(k=>F[k]&&F[k]!=="All"); }
function clearSearch(kind){ search[kind]=""; render(); }

/* A tab's title, on a shelf with dishes (drawn in index.html). */
const viewHead=(title,count)=>`<div class="viewhead"><h2>${title}</h2><span class="count">${count}</span><div class="dishes" aria-hidden="true"><svg class="all"><use href="#dishes"/></svg><svg class="few"><use href="#fewDishes"/></svg></div></div>`;

/* ---------- PREPPED ---------- */
function renderPrepped(v){
  let items=DB.prepped.slice();
  const F=FILT.prep, q=norm(search.prepped);
  if(q) items=items.filter(p=>norm(p.name).includes(q));
  if(F.cat!=="All") items=items.filter(p=>(p.category||"")===F.cat);
  if(F.loc!=="All") items=items.filter(p=>p.location===F.loc);
  const SORTP={
    fresh:(a,b)=>((daysUntil(a.bestBy)??1e9)-(daysUntil(b.bestBy)??1e9)) || cmpN(a.name,b.name),
    amount:(a,b)=>(num(a.servings)-num(b.servings)) || cmpN(a.name,b.name),
    name:(a,b)=>cmpN(a.name,b.name),
    category:(a,b)=>cmpS(a.category,b.category)||cmpN(a.name,b.name),
    location:(a,b)=>cmpS(a.location,b.location)||cmpN(a.name,b.name)
  };
  items.sort((a,b)=>F.dir*(SORTP[F.sort]||SORTP.fresh)(a,b));
  let h=viewHead("Prepped food",`${items.filter(p=>num(p.servings)>0).length} in stock`)+backupReminder();
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="prepSearch" placeholder="Search meals&hellip;" aria-label="Search meals" value="${esc(search.prepped)}">${search.prepped?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('prepped')">${ICONS.x}</button>`:""}</div>`
    +ctl("prepCat",[["All","All categories","Category"],...REC_CATS.map(c=>[c,c])],F.cat)
    +ctl("prepLoc",[["All","All locations","Location"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("prepSort",[["fresh","Sort: Freshness"],["amount","Sort: Amount"],["name","Sort: Name"],["category","Sort: Category"],["location","Sort: Location"]],F.sort)+dirBtn("prep")+`</div>`;

  if(!items.length) h+=narrowed("prepped",F)?NO_MATCH():empty("pot","No prepped meals yet","Tap the + button when you cook a batch.");
  h+=items.length?`<div class="shelf">`:"";
  items.forEach((p,at)=>{
    const bb=bestBy(p), n=num(p.servings), start=num(p.startServings);
    h+=`<div class="card meal ${lid(at)}">${tubArt(p)}
      <div><div class="nm">${esc(p.name)}</div>
        <div class="sub">${p.location?`<span>${esc(p.location)}</span>`:""}${p.category?`<span>${esc(p.category)}</span>`:""}${p.dateMade?`<span>made ${esc(shortDate(p.dateMade))}</span>`:""}${bb.text}</div>
        <div class="chips">${bb.chip}</div>
        ${p.notes?`<div class="notes">${esc(p.notes)}</div>`:""}</div>
      <div class="ctl"><div class="portion"><button onclick="bumpPrep('${p.id}',-1)" aria-label="One fewer serving">&minus;</button><div class="bar">${n>0&&start>n?`${fmtQty(n)} of ${fmtQty(start)} left`:n>0?servStr(n):"All gone"}</div><button onclick="bumpPrep('${p.id}',1)" aria-label="One more serving">+</button></div>
        <div class="cardactions"><button class="linkbtn" onclick="editPrep('${p.id}')">Edit</button><button class="linkbtn" onclick="del('prepped','${p.id}')">Delete</button></div></div>
    </div>`;
  });
  if(items.length) h+=`</div>`;
  setView(v,h);
  bindSearch("prepSearch","prepped");
  bindFilter("prepCat","cat","prep"); bindFilter("prepLoc","loc","prep"); bindSort("prepSort","prep");
}
function bumpPrep(id,d){
  const p=DB.prepped.find(x=>x.id===id); if(!p) return;
  p.servings=Math.max(0,num(p.servings)+d);
  save(); render();
  if(p.servings===0 && d<0){
    confirmDialog("\u201c"+(p.name||"This meal")+"\u201d is all gone. Remove it from Prepped?","Remove",function(){ DB.prepped=DB.prepped.filter(x=>x.id!==id); save(); render(); toast("Removed"); });
  }
}

/* ---------- INVENTORY ---------- */
function renderInventory(v){
  let items=DB.inventory.slice();
  const q=norm(search.inventory);
  if(q) items=items.filter(i=>norm(i.name).includes(q));
  const F=FILT.inv;
  if(F.cat!=="All") items=items.filter(i=>(i.category||"")===F.cat);
  if(F.loc!=="All") items=items.filter(i=>i.location===F.loc);
  const SORTI={
    name:(a,b)=>cmpN(a.name,b.name),
    cat:(a,b)=>cmpS(a.category,b.category)||cmpN(a.name,b.name),
    loc:(a,b)=>cmpS(a.location,b.location)||cmpN(a.name,b.name),
    exp:(a,b)=>((daysUntil(a.bestBy)??1e9)-(daysUntil(b.bestBy)??1e9))||cmpN(a.name,b.name),
    qty:(a,b)=>(num(a.qty)-num(b.qty))||cmpN(a.name,b.name)
  };
  items.sort((a,b)=>F.dir*(SORTI[F.sort]||SORTI.name)(a,b));
  let h=viewHead("Inventory",`${items.length} ${items.length===1?"item":"items"}`);
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="invSearch" placeholder="Search ingredients&hellip;" aria-label="Search ingredients" value="${esc(search.inventory)}">${search.inventory?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('inventory')">${ICONS.x}</button>`:""}</div>`
    +ctl("invCat",[["All","All categories","Category"],...INV_CATS.map(c=>[c,c])],F.cat)
    +ctl("invLoc",[["All","All locations","Location"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("invSort",[["name","Sort: Name"],["cat","Sort: Category"],["loc","Sort: Location"],["exp","Sort: Expiry"],["qty","Sort: Amount"]],F.sort)+dirBtn("inv")+`</div>`;

  if(!items.length) h+=narrowed("inventory",F)?NO_MATCH():empty("jarred","No inventory yet","Tap the + button to start your list.");
  h+=items.length?`<div class="jars">`:"";
  items.forEach((i,at)=>{
    itemLids[i.id]=lid(at);
    const st=levelStatus(i), bb=bestBy(i);
    h+=`<div class="card item ${lid(at)}" role="button" tabindex="0" onclick="openItem('${i.id}')">${jarArt(i)}
      <div class="under"><div class="nm">${esc(i.name)}</div><div class="stock">${esc(qtyStr(i))}</div><div class="chips">${levelChip(st)}${bb.chip}</div></div>
    </div>`;
  });
  if(items.length) h+=`</div>`;
  setView(v,h);
  bindSearch("invSearch","inventory");
  bindFilter("invCat","cat","inv"); bindFilter("invLoc","loc","inv"); bindSort("invSort","inv");
}
const levelChip=st=>st.t==="OK"?"":`<span class="chip ${st.c}">${STATUS[st.t]}</span>`;
const itemLids={};   // so a jar keeps its lid when its details open
/* Everything about one jar, with its buttons. */
function openItem(id){
  const i=DB.inventory.find(x=>x.id===id); if(!i) return;
  const bb=bestBy(i), row=(label,value)=>value?`<div class="fact"><span>${label}</span><b>${value}</b></div>`:"";
  openSheet(`<div class="rd-top ${itemLids[id]||""}">${jarArt(i)}<div><h3>${esc(i.name)}</h3><div class="sub"><span>${esc(qtyStr(i))}</span></div><div class="chips">${levelChip(levelStatus(i))}${bb.chip}</div></div></div>
    ${row("Category",esc(i.category))}${row("Location",esc(i.location))}${row("Sizes",packSub(i))}${row("Bought",esc(fmtDate(i.dateIn)))}${row("Best by",esc(fmtDate(i.bestBy)))}
    ${i.notes?`<div class="group-h">Notes</div><div class="rd-steps">${esc(i.notes)}</div>`:""}
    <div class="btnrow">${num(i.qty)>0?`<button class="btn ghost" onclick="usedUp('${i.id}')">Used it all</button>`:""}<button class="btn primary" onclick="editInv('${i.id}')">Edit</button></div>
    <div class="btnrow"><button class="btn danger" style="flex:1" onclick="del('inventory','${i.id}')">Delete</button></div>`,null,{item:i.id});
}
function usedUp(id){ const i=DB.inventory.find(x=>x.id===id); if(!i)return; i.qty=0; save(); closeSheet(); render(); toast(replaced(i)?"Marked out. You still have another one.":"Marked out. It's on your Restock list now."); }
function itemPacks(i){ if(Array.isArray(i.packs)&&i.packs.length) return i.packs.map(p=>({size:num(p.size),count:num(p.count)||1})).filter(p=>p.size>0); const e=num(i.each); if(e>0) return [{size:e,count:num(i.qty)/e}]; return []; }
function packSub(i){ const ps=itemPacks(i); if(!ps.length) return ""; const u=i.unit||"", qty=num(i.qty), sum=ps.reduce((a,p)=>a+p.size*p.count,0), tol=Math.max(0.02,Math.abs(qty)*0.02);
  if(Math.abs(sum-qty)<=tol){ const terms=ps.map(p=>{ const r=Math.round(p.count); return (Math.abs(p.count-r)<0.02&&r>1)?(r+" \u00d7 "+amountStr(p.size,u)):amountStr(p.size,u); }); return "<span>"+esc(terms.join(" + ").trim())+"</span>"; }
  const sizes=[...new Set(ps.map(p=>amountStr(p.size,u)))]; return sizes.length===1?("<span>"+esc(sizes[0]+" each")+"</span>"):""; }
function _cntDisp(c){ if(!(c>1)) return ""; const r=Math.round(c); return Math.abs(c-r)<0.02?String(r):String(fmtQty(c)); }
function packRowHTML(size,count,first,unitOpts,unit){
  const unitCell=first?`<select class="chevsel amtu" id="i_unit" onchange="amtHint()">${unitOpts}</select>`:`<span class="unitghost">${esc(unit||"")}</span>`;
  const rm=first?`<span class="pk-rm-sp"></span>`:`<button type="button" class="pk-rm" title="Remove size" onclick="rmPackLine(this)">\u00d7</button>`;
  return `<div class="packrow"><input class="pk-size" type="number" step="any" value="${esc(size)}" oninput="amtHint()" placeholder="amount"${first?' id="i_amt0"':' aria-label="Amount"'}>${unitCell}<span class="amtx">\u00d7</span><input class="pk-count" type="number" step="1" min="1" value="${esc(count)}" oninput="amtHint()" placeholder="1" title="How many" aria-label="How many"> ${rm}</div>`;
}
function addPackLine(){ const list=document.getElementById("packList"); if(!list) return; const u=(document.getElementById("i_unit")||{}).value||""; const tmp=document.createElement("div"); tmp.innerHTML=packRowHTML("","",false,"",u); const row=tmp.firstElementChild; list.appendChild(row); amtHint(); const inp=row.querySelector(".pk-size"); if(inp) inp.focus(); }
function rmPackLine(btn){ const list=document.getElementById("packList"); const row=btn.closest(".packrow"); if(!list||!row) return; if(list.querySelectorAll(".packrow").length<=1) return; row.remove(); amtHint(); }

/* ---------- RECIPES (with make-ability + sorting) ---------- */
const RANK_LABEL=["Can make now","Almost","Need more shopping","No ingredients yet"];
function makeRank(s){ if(s.need===0) return 3; if(s.makeable) return 0; if(s.missing.length<=2) return 1; return 2; }
function renderRecipes(v){
  let list=DB.recipes.map(r=>({r,s:recipeStatus(r)}));
  const q=norm(search.recipes);
  const F=FILT.rec;
  if(q) list=list.filter(x=>norm(x.r.name).includes(q)||allAltNames(x.r).some(n=>norm(n).includes(q)));
  if(F.cat!=="All") list=list.filter(x=>(x.r.category||"")===F.cat);
  if(F.make==="ready") list=list.filter(x=>x.s.makeable);
  else if(F.make==="almost") list=list.filter(x=>!x.s.makeable && x.s.need>0 && x.s.missing.length<=2);
  const cmpR = F.sort==="az" ? (a,b)=>cmpN(a.r.name,b.r.name)
    : F.sort==="cat" ? (a,b)=>cmpS(a.r.category,b.r.category)||cmpN(a.r.name,b.r.name)
    : (a,b)=>(makeRank(a.s)-makeRank(b.s))||(a.s.missing.length-b.s.missing.length)||cmpN(a.r.name,b.r.name);
  list.sort((a,b)=>F.dir*cmpR(a,b));
  const canNow=list.filter(x=>x.s.makeable).length;
  let h=viewHead("Recipes",`${canNow} you can make now`);
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="recSearch" placeholder="Search recipes&hellip;" aria-label="Search recipes" value="${esc(search.recipes)}">${search.recipes?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('recipes')">${ICONS.x}</button>`:""}</div>`
    +ctl("recCat",[["All","All categories","Category"],...REC_CATS.map(c=>[c,c])],F.cat)
    +ctl("recMake",[["All","All recipes"],["ready","Can make now"],["almost","Almost"]],F.make)
    +ctl("recSort",[["make","Sort: Best match"],["az","Sort: Name"],["cat","Sort: Category"]],F.sort)+dirBtn("rec")+`</div>`;
  if(!list.length) h+=narrowed("recipes",F)?NO_MATCH():empty("book","No recipes yet","Tap the + button to save your first one.");
  let lastHdr=null, open=false;
  list.forEach(({r,s},at)=>{
    let hdr=null;
    if(F.sort==="make") hdr=RANK_LABEL[makeRank(s)];
    else if(F.sort==="cat") hdr=r.category||"Uncategorized";
    if(hdr!==null && hdr!==lastHdr){ h+=`${open?"</div>":""}<div class="group-h">${esc(hdr)}</div><div class="books">`; lastHdr=hdr; open=true; }
    else if(!open){ h+=`<div class="books">`; open=true; }
    const line=s.need===0
      ? `<div class="missing">No ingredients added yet</div>`
      : s.missing.length
        ? `<div class="missing">Missing <b>${s.missing.map(esc).join(", ")}</b></div>`
        : `<div class="missing all">You have everything</div>`;
    h+=`<div class="card recipe ${lid(at)}" role="button" tabindex="0" onclick="openRecipe('${r.id}')"><div class="book">${foodArt(r.name,r.category)}
      <div class="nm">${esc(r.name)}</div>
      <div class="sub">${r.category?`<span>${esc(r.category)}</span>`:""}${r.servings?`<span>${servStr(r.servings)}</span>`:""}<span>${(n=>n+(n===1?" ingredient":" ingredients"))(recipeIngredientCount(r))}</span>${missingAmounts(r)?`<span>needs amounts</span>`:""}</div>
      ${line}</div>
    </div>`;
  });
  if(open) h+=`</div>`;
  setView(v,h);
  bindSearch("recSearch","recipes");
  bindFilter("recCat","cat","rec"); bindFilter("recMake","make","rec"); bindSort("recSort","rec");
}
function nutPanelHTML(r){
  const nut=recipeNutrition(r); if(!nut) return "";
  return `<div class="group-h">Nutrition per serving (estimated)</div>
    <div class="nutrow">
      <div class="nutcell"><b>${Math.round(nut.kcal)}</b><span>cal</span></div>
      <div class="nutcell"><b>${Math.round(nut.p)}g</b><span>protein</span></div>
      <div class="nutcell"><b>${Math.round(nut.c)}g</b><span>carbs</span></div>
      <div class="nutcell"><b>${Math.round(nut.f)}g</b><span>fat</span></div>
    </div>
    <div class="nutrow">
      <div class="nutcell"><b>${Math.round(nut.fiber)}g</b><span>fiber</span></div>
      <div class="nutcell"><b>${Math.round(nut.sugar)}g</b><span>sugar</span></div>
      <div class="nutcell"><b>${Math.round(nut.satfat)}g</b><span>sat fat</span></div>
      <div class="nutcell"><b>${Math.round(nut.sodium)}</b><span>sodium mg</span></div>
    </div>${nut.basedOnMade?`<div class="nuthint">based on the version you last made</div>`:""}${nut.skipped&&nut.skipped.length?`<div class="nuthint">rough estimate, no nutrition data for: ${[...new Set(nut.skipped)].map(esc).join(", ")}</div>`:""}`;
}
function recipeSources(r){ if(Array.isArray(r.sources)) return r.sources.filter(x=>x&&String(x).trim()).map(x=>String(x).trim()); return (r.source&&r.source.trim())?[r.source.trim()]:[]; }
function srcLinkHTML(u){ u=String(u).trim(); const isUrl=/^(https?:\/\/|www\.)/i.test(u)||/^[^\s]+\.[a-z]{2,}(\/|$)/i.test(u); const href=isUrl?(/^https?:/i.test(u)?u:"https://"+u):null; return href?`<a class="srclink" href="${esc(href)}" target="_blank" rel="noopener">${esc(u)}</a>`:esc(u); }
function srcRowHTML(v){ return `<div class="srcrow"><input class="src-in" type="text" value="${esc(v||"")}" placeholder="https://\u2026 or a note"><button type="button" class="pk-rm" title="Remove source" onclick="rmSrc(this)">\u00d7</button></div>`; }
function srcEditorHTML(){ const list=(rDraft.sources&&rDraft.sources.length)?rDraft.sources:[""]; return `<div class="field"><label>Source(s) <span class="lblhint">(a link or text)</span></label><div id="srcList">${list.map(srcRowHTML).join("")}</div><button type="button" class="addpack" onclick="addSrc()">+ add another source</button></div>`; }
function addSrc(){ const list=document.getElementById("srcList"); if(!list) return; const tmp=document.createElement("div"); tmp.innerHTML=srcRowHTML(""); const row=tmp.firstElementChild; list.appendChild(row); const inp=row.querySelector(".src-in"); if(inp) inp.focus(); }
function rmSrc(btn){ const list=document.getElementById("srcList"); const row=btn.closest(".srcrow"); if(!list||!row) return; if(list.querySelectorAll(".srcrow").length<=1){ const inp=row.querySelector(".src-in"); if(inp) inp.value=""; return; } row.remove(); }
function openRecipe(id, servOverride){
  const r=DB.recipes.find(x=>x.id===id); if(!r)return; const s=recipeStatus(r);
  const base=num(r.servings), cur=servOverride!=null?Math.max(1,num(servOverride)):base, factor=base>0?cur/base:1;
  let h=`<div class="rd-top">${foodArt(r.name,r.category)}<div><h3>${esc(r.name)}</h3>
    <div class="sub">${r.category?`<span>${esc(r.category)}</span>`:""}${base>0?`<span>${servStr(base)}</span>`:""}</div></div></div>
    <div class="chips">${s.makeable?`<span class="chip ok">You can make this</span>`:s.need?`<span class="chip low">Have ${s.have} of ${s.need}, missing ${s.missing.length}</span>`:`<span class="chip">No ingredients listed</span>`}</div>`;
  if(base>0) h+=`<div class="servscale">Scale to <div class="stepper"><button onclick="openRecipe('${r.id}',${cur-1})"${cur<=1?" disabled":""} aria-label="Fewer servings">&minus;</button><div class="val">${fmtQty(cur)}</div><button onclick="openRecipe('${r.id}',${cur+1})" aria-label="More servings">+</button></div> servings${cur!==base?` <button class="linkbtn" onclick="openRecipe('${r.id}')">reset</button>`:""}</div>`;
  (r.sections||[]).forEach(sec=>{
    const items=(sec.items||[]).map(it=>({optional:!!it.optional, noNut:!!it.noNut, alts:(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim())})).filter(a=>a.parts.length)})).filter(it=>it.alts.length);
    if(!items.length) return;
    h+=`<div class="group-h">${sec.title?esc(sec.title):"Ingredients"}</div>`;
    items.forEach(q=>{
      const opt=q.optional; const have=reqHave(q);
      const altsHtml=q.alts.map(alt=>alt.parts.map(p=>{const amt=showAmount(p,factor); const sh=altShort(p); const noamt=!(p.amount&&p.amount.trim()); return `<span class="alt ${partOK(p)?'alt-have':''}">${esc(p.name)}${p.prep?`<span class="prepnote">, ${esc(p.prep)}</span>`:""}${amt?` <span class="amt2">${esc(amt)}</span>`:""}${noamt?` <span class="noamt">add amount</span>`:""}${sh?` <span class="short">have ${esc(amountStr(sh.have,sh.unit))}</span>`:""}${partExpired(p)?` <span class="ingexp">expired</span>`:""}${p.note?` <span class="ingnote">(${esc(p.note)})</span>`:""}</span>`;}).join(`<span class="orsep">+</span>`)).join(`<span class="orsep">or</span>`);
      const mk=opt?(have?`<span class="mark have">${ICONS.check}</span>`:`<span class="mark opt">&ndash;</span>`):`<span class="mark ${have?'have':'no'}">${have?ICONS.check:ICONS.x}</span>`;
      h+=`<div class="rd-ing">${mk}<span class="reqtext">${altsHtml}${opt?` <span class="optnote">optional</span>`:""}${q.noNut?` <span class="optnote">not counted in nutrition</span>`:""}</span></div>`;
    });
  });
  h+=nutPanelHTML(r);
  if(r.instructions){ h+=`<div class="group-h">Instructions</div><div class="rd-steps">${parseTimers(esc(r.instructions))}</div>`; }
  if(r.notes){ h+=`<div class="group-h">Notes</div><div class="rd-steps">${esc(r.notes)}</div>`; }
  const _srcs=recipeSources(r);
  if(_srcs.length){ h+=`<div class="group-h">Source${_srcs.length>1?"s":""}</div><div class="rd-steps">${_srcs.map(srcLinkHTML).join("<br>")}</div>`; }
  h+=`<div class="btnrow">
        <button class="btn primary" onclick="openCook('${r.id}',${cur})">I made this</button>
        <button class="btn ghost" onclick="editRecipe('${r.id}')">Edit</button>
      </div>
      <div class="btnrow"><button class="btn ghost" style="flex:1" onclick="openShoppingList('${r.id}')">Shopping list</button><button class="btn ghost" style="flex:1" onclick="shareRecipe('${r.id}')">Share</button></div>
      <div class="btnrow"><button class="btn danger" style="flex:1" onclick="del('recipes','${r.id}')">Delete recipe</button></div>`;
  openSheet(h, null, {keepScroll: servOverride!=null, recipe:{id:r.id,servings:servOverride}});
}
/* ---- Share: printable / PDF / copy-as-text ---- */
function recipeText(r){
  const L=[]; L.push(r.name||"Recipe");
  const meta=[r.category, r.servings?servStr(r.servings):""].filter(Boolean).join("  \u00b7  "); if(meta) L.push(meta);
  L.push(""); L.push("INGREDIENTS");
  allReqs(r).forEach(q=>{ const line=q.alts.map(alt=>alt.parts.map(p=>p.name+(p.amount?": "+tidyAmount(p.amount):"")+(p.prep?", "+p.prep:"")+(p.note?" ("+p.note+")":"")).join(" + ")).join("  OR  "); L.push("- "+line+(q.optional?" (optional)":"")); });
  if(r.instructions&&r.instructions.trim()){ L.push(""); L.push("INSTRUCTIONS"); L.push(r.instructions.trim()); }
  if(r.notes&&r.notes.trim()){ L.push(""); L.push("NOTES"); L.push(r.notes.trim()); }
  const nut=recipeNutrition(r); if(nut){ L.push(""); L.push("Per serving (estimated): "+Math.round(nut.kcal)+" cal, "+Math.round(nut.p)+"g protein, "+Math.round(nut.c)+"g carbs, "+Math.round(nut.f)+"g fat, "+Math.round(nut.sodium)+"mg sodium"); }
  const srcs=recipeSources(r); if(srcs.length){ L.push(""); L.push(srcs.length>1?"Sources:":"Source:"); srcs.forEach(v=>L.push(v)); }
  return L.join("\n");
}
function recipePrintHTML(r){
  const meta=[r.category, r.servings?servStr(r.servings):""].filter(Boolean).join("  \u00b7  ");
  const ing=allReqs(r).map(q=>{ const line=q.alts.map(alt=>alt.parts.map(p=>`${esc(p.name)}${p.amount?` <b>${esc(tidyAmount(p.amount))}</b>`:""}${p.prep?`, <i>${esc(p.prep)}</i>`:""}${p.note?` <span class="pnote">(${esc(p.note)})</span>`:""}`).join(" + ")).join(` <span class="por">or</span> `); return `<li>${line}${q.optional?` <span class="popt">optional</span>`:""}</li>`; }).join("");
  const instr=(r.instructions&&r.instructions.trim())?`<h2>Instructions</h2><div class="pinstr">${esc(r.instructions.trim()).replace(/\n/g,"<br>")}</div>`:"";
  const notes=(r.notes&&r.notes.trim())?`<h2>Notes</h2><div class="pinstr">${esc(r.notes.trim()).replace(/\n/g,"<br>")}</div>`:"";
  const nut=recipeNutrition(r); const nutLine=nut?`<div class="pnut">Per serving (estimated): ${Math.round(nut.kcal)} cal \u00b7 ${Math.round(nut.p)}g protein \u00b7 ${Math.round(nut.c)}g carbs \u00b7 ${Math.round(nut.f)}g fat \u00b7 ${Math.round(nut.sodium)}mg sodium</div>`:"";
  const srcs=recipeSources(r); const srcBlock=srcs.length?`<h2>Source${srcs.length>1?"s":""}</h2><div class="psrc">${srcs.map(v=>esc(v)).join("<br>")}</div>`:"";
  return `<div class="psheet"><h1>${esc(r.name||"Recipe")}</h1>${meta?`<div class="pmeta">${esc(meta)}</div>`:""}${nutLine}<h2>Ingredients</h2><ul class="ping">${ing}</ul>${instr}${notes}${srcBlock}<div class="pfoot">MinKitchen</div></div>`;
}
function printRecipe(id){ const r=DB.recipes.find(x=>x.id===id); if(!r) return; let pa=document.getElementById("printArea"); if(!pa){ pa=document.createElement("div"); pa.id="printArea"; document.body.appendChild(pa); } pa.innerHTML=recipePrintHTML(r);
  const orig=document.title; document.title=(r.name||"Recipe").replace(/[\/\\]+/g," ").trim()||"Recipe";   // browser uses document.title as the default PDF filename
  let done=false; const restore=function(){ if(done) return; done=true; document.title=orig; window.removeEventListener("afterprint",restore); };
  window.addEventListener("afterprint",restore);
  setTimeout(function(){ window.print(); setTimeout(restore,3000); },30); }
function copyText(txt,msg){ if(!txt||!txt.trim()){ toast("Nothing to copy"); return; } msg=msg||"Copied to clipboard"; if(navigator.clipboard&&navigator.clipboard.writeText){ navigator.clipboard.writeText(txt).then(()=>toast(msg)).catch(()=>fallbackCopy(txt,msg)); } else fallbackCopy(txt,msg); }
function fallbackCopy(txt,msg){ try{ const ta=document.createElement("textarea"); ta.value=txt; ta.style.position="fixed"; ta.style.opacity="0"; document.body.appendChild(ta); ta.focus(); ta.select(); document.execCommand("copy"); ta.remove(); toast(msg||"Copied to clipboard"); }catch(e){ toast("Couldn\u2019t copy"); } }
function copyRecipeText(id){ const r=DB.recipes.find(x=>x.id===id); if(r) copyText(recipeText(r),"Recipe copied"); }
function shareRecipe(id){ const r=DB.recipes.find(x=>x.id===id); if(!r) return;
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg" id="shTitle"></div><div class="sharecol">'
    +'<button class="btn primary" id="shPrint">Print / Save as PDF</button>'
    +'<button class="btn ghost" id="shCopy">Copy as text</button>'
    +(navigator.share?'<button class="btn ghost" id="shShare">Share\u2026</button>':'')
    +'<button class="btn ghost" id="shCancel">Cancel</button></div>';
  box.querySelector("#shTitle").textContent="Share \u201c"+(r.name||"recipe")+"\u201d";
  box.querySelector("#shPrint").onclick=function(){ closeConfirm(); printRecipe(id); };
  box.querySelector("#shCopy").onclick=function(){ closeConfirm(); copyRecipeText(id); };
  const sh=box.querySelector("#shShare"); if(sh) sh.onclick=function(){ closeConfirm(); try{ navigator.share({title:r.name||"Recipe", text:recipeText(r)}).catch(()=>{}); }catch(e){} };
  box.querySelector("#shCancel").onclick=closeConfirm;
  $("#confirm").classList.add("show"); layers();
}
/* ---- Cook flow: auto-deplete inventory + optionally log to prepped ---- */
let cookDraft=null;
function openCook(id, servTarget){
  const r=DB.recipes.find(x=>x.id===id); if(!r) return;
  const base=num(r.servings), cur=(servTarget!=null&&num(servTarget)>0)?num(servTarget):base, factor=base>0?cur/base:1;   // honor the recipe view's scale
  const rows=[], untracked=[];
  allReqs(r).forEach(q=>{
    const alts=q.alts.map(alt=>({
      label: alt.parts.map(p=>p.name).join(" + "),
      parts: alt.parts.filter(p=>!ALWAYS_OK.has(norm(p.name))).map(p=>{ const inv=invByName(p.name); return inv?{name:p.name,invId:inv.id,unit:inv.unit,have:num(inv.qty),use:num(deductGuess(p.amount,inv))*factor}:null; }).filter(Boolean)
    }));
    if(!alts.some(a=>a.parts.length)){ if(!q.optional && !q.alts.every(a=>a.parts.every(p=>ALWAYS_OK.has(norm(p.name))))) untracked.push(reqLabel(q)); return; }
    let chosen=q.alts.findIndex(a=>altSat(a)); if(chosen<0) chosen=alts.findIndex(a=>a.parts.length); if(chosen<0) chosen=0;
    if(!alts[chosen].parts.length){ const c2=alts.findIndex(a=>a.parts.length); if(c2>=0) chosen=c2; }
    rows.push({key:reqLabel(q), optional:!!q.optional, used:!q.optional, alts, chosen});
  });
  cookDraft={id:r.id, category:r.category||"", rows, untracked, addPrep:true, servings: cur||r.servings||4, location:"Freezer", name:r.name};
  renderCook();
}
function renderCook(){
  const d=cookDraft;
  let h=`<h3>I made ${esc(d.name)}</h3>`;
  if(d.rows.length){
    h+=`<div class="group-h">Use from inventory</div>`;
    d.rows.forEach((row,i)=>{
      const alt=row.alts[row.chosen];
      const picker = row.alts.length>1
        ? `<select class="ckpick chevsel" onchange="cookPick(${i},this.value)">${row.alts.map((a,ai)=>`<option value="${ai}" ${ai===row.chosen?"selected":""}>${esc(a.label)}</option>`).join("")}</select>`
        : `<div class="ck-nm">${esc(alt.label)}</div>`;
      const head = row.optional
        ? `<div class="ckopt"><input type="checkbox" aria-label="Use ${esc(alt.label)}" ${row.used?"checked":""} onchange="cookUse(${i},this.checked)">${picker}<span class="optnote">optional</span></div>`
        : picker;
      h+=`<div class="cookgroup${row.optional&&!row.used?' off':''}">${head}`;
      if(alt.parts.length) alt.parts.forEach((p,pi)=>{
        h+=`<div class="cookrow"><div style="flex:1"><div class="ck-sub2">${row.alts.length>1||alt.parts.length>1?esc(p.name)+", ":""}have ${esc(amountStr(p.have,p.unit))}</div></div>
          <div class="stepper"><button onclick="cookAdj(${i},${pi},-1)" aria-label="Use less">&minus;</button><input class="ck-in" id="ck_${i}_${pi}" type="number" step="any" value="${fmtUse(p.use)}" aria-label="Amount of ${esc(p.name)} used" oninput="cookSet(${i},${pi},this.value)"><button onclick="cookAdj(${i},${pi},1)" aria-label="Use more">+</button></div>
          <span class="ck-u">${esc(p.unit||"")}</span></div>`;
      });
      else h+=`<div class="ck-sub2">nothing tracked to deduct</div>`;
      h+=`</div>`;
    });
  }
  if(d.untracked.length){
    h+=`<div class="hint" style="margin-top:12px">Not in inventory: ${d.untracked.map(esc).join(", ")}</div>`;
  }
  h+=`<div class="group-h">Add to prepped meals</div>
    <label class="ckline"><input type="checkbox" id="ck_add" ${d.addPrep?"checked":""} onchange="cookDraft.addPrep=this.checked"> <span>Log <b>${esc(d.name)}</b> as a prepped meal</span></label>
    <div class="grid2" style="margin-top:10px">${F("Servings made","ck_serv",d.servings,"number")}${Fsel("Location","ck_loc",LOCATIONS,d.location)}</div>
    <div class="btnrow"><button class="btn ghost" onclick="closeSheet()">Cancel</button><button class="btn primary" onclick="cookApply()">Done</button></div>`;
  openSheet(h, ()=>cookApply(), {keepScroll:true, alwaysAsk:true, form:{kind:"cook"}});
}
function cookKeepFields(){ const sv=document.getElementById("ck_serv"), lc=document.getElementById("ck_loc"); if(sv) cookDraft.servings=sv.value; if(lc) cookDraft.location=lc.value; }
function cookPick(i,ai){ cookKeepFields(); cookDraft.rows[i].chosen=num(ai); renderCook(); }
function cookUse(i,checked){ cookKeepFields(); cookDraft.rows[i].used=checked; renderCook(); }
function cookSet(i,pi,v){ const p=cookDraft.rows[i].alts[cookDraft.rows[i].chosen].parts[pi]; p.use=Math.max(0,num(v)); }
function cookAdj(i,pi,dl){ const p=cookDraft.rows[i].alts[cookDraft.rows[i].chosen].parts[pi]; p.use=Math.max(0,+(num(p.use)+dl).toFixed(4)); const el=document.getElementById("ck_"+i+"_"+pi); if(el) el.value=fmtUse(p.use); }
function cookApply(){
  const d=cookDraft;
  const addPrep=document.getElementById("ck_add").checked;
  const serv=Math.max(0,num(val("ck_serv")))||num(d.servings)||1;
  const loc=val("ck_loc");
  let used=false;
  d.rows.forEach(row=>{ if(!row.used) return; row.alts[row.chosen].parts.forEach(p=>{ if(num(p.use)>0){ used=true; const inv=DB.inventory.find(z=>z.id===p.invId); if(inv){ const left=+(num(inv.qty)-num(p.use)).toFixed(4); inv.qty=left<0.005?0:left; } } }); });
  const lm={}; d.rows.forEach(row=>{ lm[row.key]={alt:row.chosen, used:!!row.used}; }); const rec=DB.recipes.find(x=>x.id===d.id); if(rec) rec.lastMade=lm;
  if(addPrep) DB.prepped.push({id:uid(), name:d.name, category:d.category||"", servings:serv, startServings:serv, location:loc, dateMade:today(), bestBy:"", notes:""});
  save(); closeSheet(); TAB = addPrep ? "prepped" : "inventory"; toast(used?"Inventory updated":addPrep?"Added to prepped meals":"Nothing changed"); render();
}

/* ---------- RESTOCK ---------- */
/* An empty item isn't on the list while there's another with the same name to use. */
function replaced(i){ const other=invByName(i.name); return num(i.qty)<=0&&!!other&&num(other.qty)>0&&!isExpired(other); }
function restockView(){
  const F=FILT.restock, rq=norm(search.restock);
  let low=DB.inventory.filter(i=>restockStatus(i).t!=="OK"&&!replaced(i));
  if(rq) low=low.filter(i=>norm(i.name).includes(rq));
  if(F.loc!=="All") low=low.filter(i=>i.location===F.loc);
  if(F.status!=="All") low=low.filter(i=>restockStatus(i).t===F.status);
  const rank=i=>{const t=restockStatus(i).t; return t==="OUT"?0:t==="EXPIRED"?1:2;};
  const SORTR={
    status:(a,b)=>(rank(a)-rank(b))||cmpN(a.name,b.name),
    name:(a,b)=>cmpN(a.name,b.name),
    location:(a,b)=>cmpS(a.location,b.location)||cmpN(a.name,b.name),
    amount:(a,b)=>(num(a.qty)-num(b.qty))||cmpN(a.name,b.name)
  };
  low.sort((a,b)=>F.dir*(SORTR[F.sort]||SORTR.status)(a,b));
  // ingredients recipes need that aren't in inventory at all
  const stockedNames=new Set(DB.inventory.map(i=>norm(i.name)));
  const untracked=new Set();
  DB.recipes.forEach(r=>allReqs(r).forEach(q=>{ if(q.optional) return;
    const gaps=q.alts.map(a=>a.parts.filter(p=>!stockedNames.has(norm(p.name))&&!ALWAYS_OK.has(norm(p.name))));
    if(gaps.some(g=>!g.length)) return;                                    // one of its options is all in inventory
    if(gaps.every((g,i)=>g.length===q.alts[i].parts.length)) untracked.add(reqLabel(q));
    else gaps.sort((a,b)=>a.length-b.length)[0].forEach(p=>untracked.add(p.name)); }));
  const unt=[...untracked].filter(n=>!rq||norm(n).includes(rq)).sort();
  const showUnt = F.loc==="All" && F.status==="All" && unt.length>0;
  // inventory and prepped food expiring within SOON_DAYS (prepped also when already expired;
  // expired inventory is already on the restock list). Items you have none of are skipped.
  let soon=[];
  if(F.status==="All"||F.status==="SOON"){
    DB.inventory.forEach(i=>{ const dd=daysUntil(i.bestBy); if(dd!==null&&dd>=0&&dd<=SOON_DAYS&&num(i.qty)>0) soon.push({kind:"inv",item:i,dd}); });
    DB.prepped.forEach(p=>{ const dd=daysUntil(p.bestBy); if(dd!==null&&dd<=SOON_DAYS&&num(p.servings)>0) soon.push({kind:"prep",item:p,dd}); });
    if(rq) soon=soon.filter(x=>norm(x.item.name).includes(rq));
    if(F.loc!=="All") soon=soon.filter(x=>x.item.location===F.loc);
    soon.sort((a,b)=>(a.dd-b.dd)||cmpN(a.item.name,b.item.name));
  }
  if(F.status==="SOON") low=[];
  return {F, low, unt: showUnt?unt:[], showUnt, soon};
}
function renderRestock(v){
  const {F, low, unt, showUnt, soon}=restockView();
  let h=viewHead("Restock list",`${low.length} to restock`);
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="rstSearch" placeholder="Search restock&hellip;" aria-label="Search restock" value="${esc(search.restock)}">${search.restock?`<button class="clearx" title="Clear search" aria-label="Clear search" onclick="clearSearch('restock')">${ICONS.x}</button>`:""}</div>`
    +ctl("rstLoc",[["All","All locations","Location"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("rstStatus",[["All","Any status"],["OUT","Out"],["EXPIRED","Expired"],["LOW","Low"],["SOON","Use soon"]],F.status)
    +ctl("rstSort",[["status","Sort: Status"],["name","Sort: Name"],["location","Sort: Location"],["amount","Sort: Amount left"]],F.sort)
    +dirBtn("restock")+`</div>`;
  const restock=low.length||showUnt;
  if(soon.length&&restock) h+=`<div class="cols">`;
  if(soon.length){
    h+=`<div><div class="group-h">Use soon</div><div class="panel receipt">`;
    soon.forEach(x=>{ const it=x.item, isPrep=x.kind==="prep";
      const when = x.dd<0 ? `Expired ${esc(shortDate(it.bestBy))}` : x.dd===0 ? "Today" : x.dd===1 ? "Tomorrow" : `${x.dd} days`;
      h+=`<div class="card soon" onclick="${isPrep?'editPrep':'editInv'}('${it.id}')" role="button" tabindex="0" title="Tap to edit">${foodArt(it.name,it.category)}<div><div class="nm">${esc(it.name)}</div>
        <div class="sub"><span>${isPrep?"Prepped":"Inventory"}</span><span>${isPrep?servStr(it.servings):`have ${esc(qtyStr(it))}`}</span>${it.location?`<span>${esc(it.location)}</span>`:""}</div></div><span class="chip ${x.dd<0?'exp':'low'}">${when}</span></div>`; });
    h+=`</div></div>`;
  }
  if(!low.length && !showUnt && !soon.length) h+= F.status==="SOON" && !norm(search.restock) && F.loc==="All" ? empty("cart","Nothing expiring soon","Nothing in Inventory or Prepped expires in the next "+SOON_DAYS+" days.") : narrowed("restock",F) ? NO_MATCH() : empty("cart","All stocked up","Nothing is low or out, and nothing is expiring soon.");
  if(restock) h+=`<div>`;
  if(low.length) h+=(soon.length?`<div class="group-h">Restock</div>`:"")+`<div class="panel receipt">`+low.map(i=>{ const st=restockStatus(i);
    return `<div class="card">${foodArt(i.name,i.category)}<div><div class="nm">${esc(i.name)}</div>
      <div class="sub"><span>have ${esc(qtyStr(i))}</span>${isExpired(i)?`<span class="ingexp">expired ${esc(shortDate(i.bestBy))}</span>`:""}${i.category?`<span>${esc(i.category)}</span>`:""}${i.location?`<span>${esc(i.location)}</span>`:""}</div></div><span class="chip ${st.t==="EXPIRED"?"exp":st.c}">${STATUS[st.t]}</span></div>`; }).join("")+`</div>`;
  if(showUnt) h+=`<div class="group-h">Needed by recipes</div><div class="panel receipt">`+unt.map(n=>`<div class="card">${foodArt(n)}<div class="nm">${esc(n)}</div><span class="chip out">Missing</span></div>`).join("")+`</div>`;
  if(restock) h+=`</div>`;
  if(soon.length&&restock) h+=`</div>`;
  setView(v,h);
  bindSearch("rstSearch","restock");
  bindFilter("rstLoc","loc","restock"); bindFilter("rstStatus","status","restock"); bindSort("rstSort","restock");
}
function copyRestock(){
  const {low, unt}=restockView();
  const lines=low.map(i=>"- "+i.name+" ("+restockStatus(i).t+")").concat(unt.map(n=>"- "+n+" (missing)"));
  copyText(lines.join("\n"));
}
function shopLists(id){ const r=DB.recipes.find(x=>x.id===id); const s=recipeStatus(r); const optMissing=allReqs(r).filter(q=>q.optional&&!reqHave(q)).map(q=>missingLabel(q)); return {r,s,optMissing}; }
function openShoppingList(id){
  const {r,s,optMissing}=shopLists(id); let h=`<h3>Shopping list</h3>`;
  if(s.missing.length) h+=`<div class="group-h">For ${esc(r.name)}</div>`+s.missing.map(m=>`<div class="shopitem">${esc(m)}</div>`).join("");
  if(optMissing.length) h+=`<div class="group-h">Optional for ${esc(r.name)}</div>`+optMissing.map(m=>`<div class="shopitem">${esc(m)}</div>`).join("");
  if(!s.missing.length && !optMissing.length) h+=`<div class="rd-steps">You have everything for this recipe.</div>`;
  h+=`<div class="btnrow"><button class="btn ghost" onclick="copyShop('${id}')">Copy</button><button class="btn primary" onclick="closeSheet()">Done</button></div>`;
  openSheet(h);
}
function copyShop(id){
  const {s,optMissing}=shopLists(id); const lines=[];
  s.missing.forEach(m=>lines.push("- "+m));
  optMissing.forEach(m=>lines.push("- "+m+" (optional)"));
  const txt=lines.join("\n");
  copyText(txt);
}

/* ============================ FORMS ============================ */
function editPrep(id,pre){
  const p = id?DB.prepped.find(x=>x.id===id):Object.assign({name:"",servings:4,location:"Freezer",dateMade:today(),bestBy:"",notes:""},pre||{});
  openSheet(`<h3>${id?"Edit":"Add"} prepped meal</h3>
    ${F("Meal name","p_name",p.name)}
    ${Fsel("Category","p_cat",["",...REC_CATS],p.category||"")}
    <div class="grid2">${F("Servings","p_serv",p.servings,"number")}${Fsel("Location","p_loc",LOCATIONS,p.location)}</div>
    <div class="grid2">${Fdate("Date made","p_made",p.dateMade)}${Fdate("Best by","p_best",p.bestBy)}</div>
    ${Ftext("Notes","p_notes",p.notes)}
    ${saveRow(()=>savePrep(id))}`, ()=>savePrep(id), {form:{kind:"prep",id}});
}
/* Unit choices, keeping a unit that isn't on the list ("bottle") instead of dropping it. */
function unitOptions(cur){ cur=cur||"";
  const same=u=>normUnit(u)===normUnit(cur)&&(u!==""||!cur), all=UNITS.some(same)?UNITS:[cur,...UNITS];
  return all.map(u=>`<option value="${esc(u)}"${same(u)?" selected":""}>${u===""?"unit":esc(u)}</option>`).join(""); }
function withCurrent(opts,cur){ return !cur||opts.includes(cur)?opts:[...opts,cur]; }
function savePrep(id){
  const o={name:val("p_name").trim(),category:val("p_cat"),servings:Math.max(0,num(val("p_serv"))),location:val("p_loc"),
    dateMade:val("p_made"),bestBy:val("p_best"),notes:val("p_notes").trim()};
  if(!o.name) return toast("Name required");
  const t=id&&DB.prepped.find(x=>x.id===id);     // gone if the other device deleted it meanwhile: added back below
  if(t){ const wasOut=num(t.servings)<=0; Object.assign(t,o);
    if(o.servings>0&&(wasOut||o.servings>num(t.startServings))) t.startServings=o.servings; if(t.startServings===undefined) t.startServings=o.servings; delete t.alertAt; }
  else { o.id=uid(); o.startServings=o.servings; DB.prepped.push(o); }
  savedMsg="Saved"; save(); closeSheet(); render();
}
function editInv(id,pre){
  const i = id?DB.inventory.find(x=>x.id===id):Object.assign({name:"",category:"",qty:1,unit:"",location:"Fridge",dateIn:"",bestBy:"",notes:""},pre||{});
  const nameField=`<div class="field"><label for="i_name">Ingredient</label><input id="i_name" type="text" value="${esc(i.name)}" oninput="onIngName(this.value)"></div>`;
  const catField=`<div class="field"><label for="i_cat">Category ${id?"":"(auto)"}</label><select class="chevsel" id="i_cat" onchange="this.dataset.userset=1">${withCurrent(["",...INV_CATS],i.category).map(o=>`<option value="${esc(o)}" ${o===(i.category||"")?"selected":""}>${o?esc(o):"None"}</option>`).join("")}</select></div>`;
  const locField=`<div class="field"><label for="i_loc">Location ${id?"":"(auto)"}</label><select class="chevsel" id="i_loc" onchange="this.dataset.userset=1">${withCurrent(["",...LOCATIONS],i.location).map(o=>`<option value="${esc(o)}" ${o===(i.location||"")?"selected":""}>${o?esc(o):"None"}</option>`).join("")}</select></div>`;
  const c=i.conv||{};
  const uopt=(id2,cur)=>`<select class="chevsel" id="${id2}">${unitOptions(cur)}</select>`;
  const convField=`<div class="field"><label for="c_an">Conversion (optional)</label>
    <div class="convrow">
      <input id="c_an" type="number" step="any" placeholder="1" value="${c.an!=null?esc(c.an):""}">
      ${uopt("c_au",c.au||"cup")}
      <span class="conveq">=</span>
      <input id="c_bn" type="number" step="any" placeholder="205" value="${c.bn!=null?esc(c.bn):""}">
      ${uopt("c_bu",c.bu||"g")}
    </div>
    <div class="subhint" id="c_hint"></div></div>`;
  const unitOpts=unitOptions(i.unit);
  let _lines;
  if(!id){ _lines=[{size:"",count:""}]; }
  else { const _st=itemPacks(i), _sum=_st.reduce((a,p)=>a+p.size*p.count,0), _tol=Math.max(0.02,num(i.qty)*0.02);
    _lines=(_st.length && Math.abs(_sum-num(i.qty))<=_tol) ? _st.map(p=>({size:fmtQty(p.size),count:_cntDisp(p.count)})) : [{size:parseFloat(num(i.qty).toFixed(4)),count:""}]; }
  const _rows=_lines.map((ln,idx)=>packRowHTML(ln.size,ln.count,idx===0,unitOpts,i.unit)).join("");
  const amtGroup=`<div class="field"><label for="i_amt0">Amount <span class="lblhint">(one line per size)</span></label>
    <div id="packList">${_rows}</div>
    <button type="button" class="addpack" onclick="addPackLine()">+ add another size</button>
    <div class="subhint" id="i_amthint"></div></div>`;
  openSheet(`<h3>${id?"Edit":"Add"} inventory item</h3>
    ${nameField}
    ${amtGroup}
    <div class="grid2">${catField}${locField}</div>
    <div class="grid2">${Fdate("Date bought","i_in",i.dateIn)}${Fdate("Best by","i_best",i.bestBy)}</div>
    ${convField}
    ${Ftext("Notes","i_notes",i.notes)}
    ${saveRow(()=>saveInv(id))}`, ()=>saveInv(id), {form:{kind:"inv",id}});
  if(id){ ["i_cat","i_loc"].forEach(x=>{const s=document.getElementById(x); if(s)s.dataset.userset=1;}); }  // don't auto-change an existing item
  else onIngName(i.name);
  updateConvHint(); amtHint();
}
function saveInv(id){
  const rows=[...document.querySelectorAll("#packList .packrow")].map(function(row){ return {size:num((row.querySelector(".pk-size")||{}).value), count:num((row.querySelector(".pk-count")||{}).value)||1}; }).filter(p=>p.size>0);
  const total=Math.round(rows.reduce((a,p)=>a+p.size*p.count,0)*1e4)/1e4;
  const o={name:val("i_name").trim(),category:val("i_cat"),qty:total,unit:val("i_unit"),
    location:val("i_loc"),dateIn:val("i_in"),bestBy:val("i_best"),notes:val("i_notes").trim()};
  if(!o.name) return toast("Name required");
  const t=id&&DB.inventory.find(x=>x.id===id);     // gone if the other device deleted it meanwhile: added back below
  if(!t&&total<=0) return toast("Amount required");
  const multi = rows.length>1 || rows.some(p=>p.count>1);
  if(multi) o.packs=rows.map(p=>({size:p.size,count:p.count}));
  const an=num(val("c_an")), bn=num(val("c_bn")), au=val("c_au"), bu=val("c_bu");
  const conv=(an>0&&bn>0&&au&&bu)?{an,au,bn,bu}:null;
  if(conv) o.conv=conv;
  if(t){ const wasOut=num(t.qty)<=0; Object.assign(t,o);
    if(!conv) delete t.conv;
    if(!multi) delete t.packs;
    delete t.each;
    if(o.qty>0&&(wasOut||o.qty>num(t.startQty))||t.startQty===undefined) t.startQty=o.qty; delete t.alertAt; }
  else { o.id=uid(); o.startQty=o.qty; DB.inventory.push(o); }
  savedMsg="Saved"; save(); closeSheet(); render();
}
let rDraft=null;
function blankPart(){ return {name:"",amount:"",prep:""}; }
function blankItem(){ return {optional:false, alts:[{parts:[blankPart()]}]}; }
function blankSection(){ return {title:"", items:[blankItem()]}; }
function editRecipe(id){
  const r = id?DB.recipes.find(x=>x.id===id):{name:"",category:"Main",servings:4,instructions:"",notes:"",sections:[blankSection()]};
  rDraft={ id:id||null, name:r.name||"", category:r.category||"Main", servings:r.servings||"", instructions:r.instructions||"", notes:r.notes||"", sources: Array.isArray(r.sources)?r.sources.slice():(r.source?[r.source]:[]),
    sections: JSON.parse(JSON.stringify((r.sections&&r.sections.length)?r.sections:[blankSection()])) };
  rDraft.sections.forEach(s=>{ if(!s.items||!s.items.length) s.items=[blankItem()]; s.items.forEach(it=>{ if(!it.alts||!it.alts.length) it.alts=[{parts:[blankPart()]}]; it.alts.forEach(a=>{ if(!a.parts||!a.parts.length) a.parts=[blankPart()]; }); }); });
  openSheet(recipeForm(), ()=>saveRecipe(), {form:{kind:"recipe",id}});
}
function recipeForm(){
  const invOpts=DB.inventory.slice().sort((a,b)=>norm(a.name)<norm(b.name)?-1:1).map(i=>`<option value="${esc(i.name)}">`).join("");
  return `<h3>${rDraft.id?"Edit":"Add"} recipe</h3>
    <datalist id="invNames">${invOpts}</datalist>
    ${F("Recipe name","r_name",rDraft.name)}
    <div class="grid2">${Fsel("Category","r_cat",REC_CATS,rDraft.category)}${F("Servings","r_serv",rDraft.servings,"number")}</div>
    <div class="fieldhead">Ingredients</div>
    <div id="secWrap">${secEditorHTML()}</div>
    ${Ftext("Instructions","r_instr",rDraft.instructions)}
    ${Ftext("Notes","r_notes",rDraft.notes)}
    ${srcEditorHTML()}
    ${saveRow(()=>saveRecipe())}`;
}
function secRerender(){ const w=document.getElementById("secWrap"); if(w){ const refocus=focusMark(w); w.innerHTML=secEditorHTML(); enhanceSelects(w); refocus(); } }
function secEditorHTML(){
  return rDraft.sections.map((sec,si)=>`
    <div class="sec">
      <div class="sechead">
        <input class="sectitle" placeholder="Section name (optional)" aria-label="Section name" value="${esc(sec.title)}" oninput="rDraft.sections[${si}].title=this.value">
        <span class="reqctrls">${rDraft.sections.length>1?`<button title="move up" onclick="moveSection(${si},-1)">↑</button><button title="move down" onclick="moveSection(${si},1)">↓</button><button title="remove section" onclick="rmSection(${si})">✕</button>`:""}</span>
      </div>
      ${sec.items.map((it,ii)=>reqHTML(si,ii,it)).join("")}
      <button type="button" class="addline" onclick="addItem(${si})">+ add ingredient</button>
    </div>`).join("")
    +`<button type="button" class="addsec" onclick="addSection()">+ add section</button>`;
}
function reqHTML(si,ii,it){
  let body="";
  it.alts.forEach((alt,ai)=>{
    if(ai>0) body+=`<div class="orline"><span>or</span></div>`;
    alt.parts.forEach((p,pi)=>{ body+=partRowHTML(si,ii,ai,pi,p); });
    if(ai>0 || alt.parts.length>1) body+=`<div class="andline"><button type="button" class="linkbtn" onclick="addPart(${si},${ii},${ai})">+ and (combine into this substitute)</button></div>`;
  });
  return `<div class="req">
    <div class="reqbar"><label class="optchk"><input type="checkbox" ${it.optional?"checked":""} onchange="rDraft.sections[${si}].items[${ii}].optional=this.checked"> optional</label><label class="optchk"><input type="checkbox" ${it.noNut?"checked":""} onchange="rDraft.sections[${si}].items[${ii}].noNut=this.checked"> skip nutrition</label><span class="reqctrls"><button title="move up" onclick="moveItem(${si},${ii},-1)">↑</button><button title="move down" onclick="moveItem(${si},${ii},1)">↓</button><button title="remove ingredient" onclick="rmItem(${si},${ii})">✕</button></span></div>
    ${body}
    <div class="orsubline"><button type="button" class="linkbtn" onclick="addAlt(${si},${ii})">+ or (substitute / choice)</button></div>
  </div>`;
}
/* An amount as the form's two boxes show it. Ranges ("2-3 cloves") and words ("to taste") need
   a text box: a number box can't hold them. */
function amtBoxes(amount){
  const t=plainFractions(amount||""), range=t.match(/^(\d[\d\s\/.,]*?)\s*(?:-|\u2013|to\b)\s*(\d+(?:[\s\/.,]+\d+)*)\s*(.*)$/i);
  if(range) return {type:"text",amt:range[1]+"-"+range[2],unit:range[3].toLowerCase()};
  const p=parseAmt(amount); if(p&&p.n!=null) return {type:"number",amt:parseFloat(p.n.toFixed(3)),unit:p.unit};
  return t?{type:"text",amt:amount,unit:"",words:true}:{type:"number",amt:"",unit:""};
}
function partRowHTML(si,ii,ai,pi,p){
  const box=amtBoxes(p.amount), uopts=unitOptions(box.unit);
  return `<div class="altrow">
    <span class="orlbl">${pi>0?"+":""}</span>
    <input class="altname" list="invNames" placeholder="ingredient" aria-label="Ingredient" value="${esc(p.name)}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].name=this.value">
    <input class="altnum${box.words?" words":""}" type="${box.type}" step="any" placeholder="amt" aria-label="Amount" value="${esc(box.amt)}" id="pn_${si}_${ii}_${ai}_${pi}" oninput="partAmt(${si},${ii},${ai},${pi})">
    <select class="altunit chevsel" id="pu_${si}_${ii}_${ai}_${pi}" onchange="partAmt(${si},${ii},${ai},${pi})">${uopts}</select>
    <button class="altx" title="remove" onclick="rmPart(${si},${ii},${ai},${pi})">✕</button>
  </div>
  <div class="partmeta"><input class="altprep" placeholder="prep (optional)" aria-label="Prep" value="${esc(p.prep||'')}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].prep=this.value"><input class="altprep" placeholder="note (optional)" aria-label="Note" value="${esc(p.note||'')}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].note=this.value"></div>`;
}
function partAmt(si,ii,ai,pi){ const nEl=document.getElementById("pn_"+si+"_"+ii+"_"+ai+"_"+pi),uEl=document.getElementById("pu_"+si+"_"+ii+"_"+ai+"_"+pi); const n=(nEl.value||"").trim(),u=(uEl.value||"").trim(); rDraft.sections[si].items[ii].alts[ai].parts[pi].amount = n?(u?n+" "+u:n):""; }
function addSection(){ rDraft.sections.push(blankSection()); secRerender(); }
function rmSection(si){ rDraft.sections.splice(si,1); if(!rDraft.sections.length) rDraft.sections=[blankSection()]; secRerender(); }
function addItem(si){ rDraft.sections[si].items.push(blankItem()); secRerender(); }
function moveItem(si,ii,dir){ const a=rDraft.sections[si].items; const j=ii+dir; if(j<0||j>=a.length) return; const t=a[ii]; a[ii]=a[j]; a[j]=t; secRerender(); }
function moveSection(si,dir){ const a=rDraft.sections; const j=si+dir; if(j<0||j>=a.length) return; const t=a[si]; a[si]=a[j]; a[j]=t; secRerender(); }
function rmItem(si,ii){ rDraft.sections[si].items.splice(ii,1); if(!rDraft.sections[si].items.length) rDraft.sections[si].items=[blankItem()]; secRerender(); }
function addAlt(si,ii){ rDraft.sections[si].items[ii].alts.push({parts:[blankPart()]}); secRerender(); }
function addPart(si,ii,ai){ rDraft.sections[si].items[ii].alts[ai].parts.push(blankPart()); secRerender(); }
function rmPart(si,ii,ai,pi){ const alt=rDraft.sections[si].items[ii].alts[ai]; alt.parts.splice(pi,1); if(!alt.parts.length){ rmAlt(si,ii,ai); return; } secRerender(); }
function rmAlt(si,ii,ai){ const alts=rDraft.sections[si].items[ii].alts; alts.splice(ai,1); if(!alts.length){ alts.push({parts:[blankPart()]}); } secRerender(); }
function saveRecipe(){
  const name=val("r_name").trim(); if(!name) return toast("Name required");
  const sections=rDraft.sections.map(sec=>({
    title:(sec.title||"").trim(),
    items:(sec.items||[]).map(it=>({optional:!!it.optional,noNut:!!it.noNut,alts:(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim()).map(p=>({name:p.name.trim(),amount:(p.amount||"").trim(),prep:(p.prep||"").trim(),note:(p.note||"").trim()}))})).filter(a=>a.parts.length)})).filter(it=>it.alts.length)
  })).filter(sec=>sec.items.length);
  if(!sections.length) sections.push({title:"",items:[]});
  const sources=[...document.querySelectorAll("#srcList .src-in")].map(el=>el.value.trim()).filter(Boolean);
  const o={name, category:val("r_cat"), servings:num(val("r_serv"))>0?val("r_serv"):"", instructions:val("r_instr").trim(), notes:val("r_notes").trim(), sections};
  if(sources.length) o.sources=sources;
  const t=rDraft.id&&DB.recipes.find(x=>x.id===rDraft.id);
  if(t){ Object.assign(t,o); if(!sources.length) delete t.sources; delete t.source; } else { o.id=uid(); DB.recipes.push(o); }
  savedMsg="Saved"; save(); closeSheet(); render();
}
function del(kind,id){ const arr=DB[kind]; const it=arr.find(x=>x.id===id); if(!it) return; confirmDialog("Delete \u201c"+(it.name||"this")+"\u201d?","Delete",function(){ DB[kind]=DB[kind].filter(x=>x.id!==id); save(); closeSheet(); render(); toast("Deleted"); }); }

function F(label,id,v,type){ return `<div class="field"><label for="${id}">${label}</label><input id="${id}" type="${type||'text'}"${type==="number"?' min="0" step="any"':""} value="${esc(v)}"></div>`; }
function Fdate(label,id,v){ return `<div class="field"><label for="${id}">${label}</label><input id="${id}" type="date" value="${esc(v)}"></div>`; }
function Ftext(label,id,v){ return `<div class="field"><label for="${id}">${label}</label><textarea id="${id}">${esc(v)}</textarea></div>`; }
function Fsel(label,id,opts,cur){ return `<div class="field"><label for="${id}">${label}</label><select class="chevsel" id="${id}">${withCurrent(opts,cur).map(o=>`<option value="${esc(o)}" ${o===cur?"selected":""}>${o?esc(o):"None"}</option>`).join("")}</select></div>`; }
function saveRow(fn){ window.__save=fn; return `<div class="btnrow"><button class="btn ghost" onclick="closeSheet()">Cancel</button><button class="btn primary" onclick="window.__save()">Save</button></div>`; }
function val(id){ const el=document.getElementById(id); return el?el.value:""; }
function today(){ return isoOf(new Date()); }   // local date (not UTC)

/* ============================ SHEET / TOAST / MENU ============================ */
/* Call after a form, question or the menu opens or closes. The page behind can't be reached
   while one is open, and it gets its own history step, so the phone's back gesture closes it
   instead of leaving the app (and losing what was typed). */
let ownBack=false, cameFrom=null;
const isOpen=id=>$(id).classList.contains("show");
const inStep=()=>!!(history.state&&history.state.layer);
function layers(){
  const open=anythingOpen(), any=open||isOpen("#menu");
  if(open&&!$("#view").inert) cameFrom=document.activeElement;
  ["header","#view","#fab","#nav"].forEach(x=>{ $(x).inert=open; }); $("#scrim").inert=isOpen("#confirm");
  const box=isOpen("#confirm")?$("#confirmBox"):isOpen("#scrim")?$("#sheet"):null;
  if(box){ if(!box.contains(document.activeElement)) box.focus({preventScroll:true}); }
  else if(cameFrom){ if(cameFrom.isConnected) cameFrom.focus({preventScroll:true}); cameFrom=null; }
  if(any&&!inStep()) history.pushState({layer:1,place:PLACE_ID},"");
  else if(!any) setTimeout(()=>{ if(!ownBack&&inStep()&&!anythingOpen()&&!isOpen("#menu")){ ownBack=true; history.back(); } },0);
}
window.addEventListener("popstate",()=>{
  if(ownBack) ownBack=false;
  else if(_cselActive||_calActive){ closeCsel(); closeCal(); }
  else if(isOpen("#confirm")) closeConfirm();
  else if(isOpen("#scrim")) leaveSheet();
  else if(isOpen("#menu")) showMenu(false);
  layers();
});
let sheetGuard=null;
let sheetSnap=null;
let sheetRecipe=null, sheetItem=null, sheetForm=null;   // the recipe or jar being read or the form being filled in, if that's what is open
function sheetState(){ return JSON.stringify([...$("#sheet").querySelectorAll("input,select,textarea")].map(e=>e.type==="checkbox"?e.checked:e.value)); }
function openSheet(html,guard,opts){ opts=opts||{};
  const wasOpen=$("#scrim").classList.contains("show"), old=$("#sheet .sheet-scroll"), top=(opts.keepScroll&&wasOpen&&old)?old.scrollTop:0, refocus=focusMark($("#sheet"));
  sheetGuard=guard||null; sheetRecipe=opts.recipe||null; sheetItem=opts.item||null; sheetForm=opts.form||null; $("#sheet").innerHTML='<div class="sheet-scroll">'+html+'</div>'; enhanceSelects($("#sheet")); enhanceDates($("#sheet")); $("#scrim").classList.add("show"); refocus(); layers();
  const h3=$("#sheet h3"); if(h3) $("#sheet").setAttribute("aria-label",h3.textContent);
  if(top) $("#sheet .sheet-scroll").scrollTop=top;
  sheetSnap=(guard&&!opts.alwaysAsk)?sheetState():null; }
function closeSheet(){ sheetGuard=null; sheetSnap=null; $("#scrim").classList.remove("show"); layers(); savePlace(); setTimeout(refreshIfStale,0); }
function leaveSheet(){ if(sheetGuard && (sheetSnap===null || sheetState()!==sheetSnap)) askSave(); else closeSheet(); }
function confirmDialog(msg,yesLabel,onYes){
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg"></div><div class="btnrow"><button class="btn ghost" id="cfno">Cancel</button><button class="btn danger" id="cfyes"></button></div>';
  box.querySelector(".cfmsg").textContent=msg;
  const y=box.querySelector("#cfyes"); y.textContent=yesLabel||"Delete"; y.onclick=function(){ closeConfirm(); onYes(); };
  box.querySelector("#cfno").onclick=closeConfirm;
  $("#confirm").classList.add("show"); layers();
}
function closeConfirm(){ $("#confirm").classList.remove("show"); layers(); setTimeout(refreshIfStale,0); }
function askSave(){
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg">Save your changes?</div><div class="btnrow cfsave3"><button class="btn ghost" id="cfkeep">Keep editing</button><button class="btn danger" id="cfdiscard">Discard</button><button class="btn primary" id="cfsave">Save</button></div>';
  box.querySelector("#cfkeep").onclick=closeConfirm;
  box.querySelector("#cfdiscard").onclick=function(){ closeConfirm(); sheetGuard=null; closeSheet(); };
  box.querySelector("#cfsave").onclick=function(){ const g=sheetGuard; closeConfirm(); if(g) g(); };
  $("#confirm").classList.add("show"); layers();
}
$("#scrim").onclick=e=>{ if(e.target.id==="scrim") leaveSheet(); };
$("#confirm").onclick=e=>{ if(e.target.id==="confirm") closeConfirm(); };
document.addEventListener("keydown",e=>{
  /* Enter or Space opens a clickable card, like a button. */
  if((e.key==="Enter"||e.key===" ") && e.target.matches && e.target.matches('[role="button"]:not(button)')){ e.preventDefault(); e.target.click(); return; }
  if(e.key!=="Escape"||e.defaultPrevented) return;   // dropdown/calendar handle their own Escape first
  if($("#menu").classList.contains("show")){ showMenu(false); $("#menuBtn").focus(); return; }
  if($("#confirm").classList.contains("show")){ closeConfirm(); return; }
  if($("#scrim").classList.contains("show")) leaveSheet(); });
let toastT;
function toast(m){ const t=$("#toast"); t.textContent=m; t.classList.add("show"); clearTimeout(toastT); toastT=setTimeout(hideToast,1900); }
function hideToast(){ $("#toast").classList.remove("show"); }

$("#fab").onclick=()=>{ if(TAB==="prepped")editPrep(null); else if(TAB==="inventory")editInv(null); else if(TAB==="recipes")editRecipe(null); else copyRestock(); };

function showMenu(on){ $("#menu").classList.toggle("show",on); $("#menuBtn").setAttribute("aria-expanded",on?"true":"false"); layers(); }
$("#menuBtn").onclick=e=>{ e.stopPropagation(); showMenu(!$("#menu").classList.contains("show")); };
document.body.onclick=()=>{ if(isOpen("#menu")) showMenu(false); };
$("#menu").onclick=e=>{ e.stopPropagation(); const a=e.target.dataset.act; if(!a)return; showMenu(false);
  if(a==="export")doExport(); if(a==="exporttxt")doExportTxt(); if(a==="import")$("#fileInput").click(); if(a==="phone")showPhoneSetup(); if(a==="about")showAbout(); };
function clickDownload(a,url){ a.style.display="none"; document.body.appendChild(a); a.click(); setTimeout(function(){ a.remove(); URL.revokeObjectURL(url); },4000); }
/* A reminder on the first tab once the last backup is a month old. Its date is in the kitchen's file, so the PC and phone share it. */
const BACKUP_DAYS=30;
function backupReminder(){
  const ago=daysUntil(DB.lastBackup);
  if((ago!==null&&ago>-BACKUP_DAYS)||!KINDS.some(k=>DB[k].length)) return "";
  return `<div class="backup">${art("jarred")}<div><div class="nm">Time for a backup</div><div class="sub">${ago===null?"It\u2019s one file with all your food and recipes.":`The last one was on ${esc(shortDate(DB.lastBackup))}.`}</div></div><button class="btn" onclick="doExport()" aria-label="Save a backup">Save</button></div>`; }
function doExport(){ DB.lastBackup=today(); save(); render();
  const blob=new Blob([JSON.stringify(DB,null,2)],{type:"application/json"});
  const url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download="minkitchen-data-"+today()+".json"; clickDownload(a,url); toast("Exported. Save it to Google Drive."); }
function doExportTxt(){
  const L=[], line=x=>L.push(x); const by=(a,b)=>((a.name||"").toLowerCase()<(b.name||"").toLowerCase()?-1:1);
  line("MINKITCHEN"); line("saved "+fmtDate(today())); line("");
  line("PREPPED FOOD ("+DB.prepped.length+")"); line("-------------------------");
  DB.prepped.slice().sort(by).forEach(p=>{ line("- "+p.name+": "+servStr(p.servings)+(p.category?", "+p.category:"")+(p.location?", "+p.location:"")+(p.dateMade?", made "+fmtDate(p.dateMade):"")+(p.bestBy?", best by "+fmtDate(p.bestBy):"")); if(p.notes) line("    note: "+p.notes); });
  line(""); line("INVENTORY ("+DB.inventory.length+")"); line("-------------------------");
  DB.inventory.slice().sort(by).forEach(i=>{ line("- "+i.name+": "+qtyStr(i)+(i.category?"  ["+i.category+"]":"")+(i.location?" \u00b7 "+i.location:"")+(i.dateIn?" \u00b7 bought "+fmtDate(i.dateIn):"")+(i.bestBy?" \u00b7 best by "+fmtDate(i.bestBy):"")); if(i.notes) line("    note: "+i.notes); });
  line(""); line("RECIPES ("+DB.recipes.length+")"); line("-------------------------");
  DB.recipes.slice().sort(by).forEach(r=>{ line(""); line((r.name||"Recipe").toUpperCase()+(r.category?"   ("+r.category+")":"")+(r.servings?"   \u00b7 "+servStr(r.servings):"")); const _es=recipeSources(r); if(_es.length) line("  source: "+_es.join("  |  "));
    (r.sections||[]).forEach(sec=>{ if(sec.title) line("  ["+sec.title+"]"); (sec.items||[]).forEach(it=>{ const lbl=(it.alts||[]).map(a=>(a.parts||[]).map(p=>p.name+(p.amount?" ("+tidyAmount(p.amount)+")":"")+(p.prep?", "+p.prep:"")+(p.note?" [note: "+p.note+"]":"")).join(" + ")).join("  OR  "); line("  - "+lbl+(it.optional?"  (optional)":"")); }); });
    if(r.instructions){ line("  Instructions:"); r.instructions.split(/\n/).forEach(t=>line("    "+t)); }
    if(r.notes) line("  Notes: "+r.notes);
  });
  const blob=new Blob([L.join("\n")],{type:"text/plain"}), url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download="minkitchen-"+today()+".txt"; clickDownload(a,url); toast("Readable list downloaded"); }
$("#fileInput").onchange=async e=>{ const f=e.target.files[0]; if(!f)return; const text=await f.text(); e.target.value="";
  if(!started){ firstSave(text); return; }
  const d=readKitchen(text); if(!d){ toast("That file didn't look right"); return; }
  confirmDialog("Replace ALL current data with this backup file?","Replace",function(){ d.lastBackup=lastBackup(DB,d)||undefined; DB=d; savedMsg="Data imported"; save(); render(); }); };
function showAbout(){ openSheet(`<h3>About &amp; sync</h3>
  <div class="rd-steps">Your kitchen is saved in <a href="https://github.com/${REPO}" target="_blank" rel="noopener">MinKitchen-Data</a>, a private repository on your GitHub. Your PC and phone both use it, so they always match. Without internet, changes wait on the device and save when it\u2019s back.

Use <b>Export my data</b> now and then to keep a spare copy.</div>
  <div class="btnrow"><button class="btn ghost" onclick="closeSheet();showConnect()">Change access key</button><button class="btn primary" onclick="closeSheet()">Got it</button></div>`); }

/* ---- instruction timers ---- */
const TIMER_RE=(function(){
  const n="(?:\\d+\\s+\\d+/\\d+|\\d+/\\d+|\\d+(?:\\.\\d+)?\\s*[\u00bd\u00bc\u00be\u2153\u2154]?|[\u00bd\u00bc\u00be\u2153\u2154])";
  const h="(?:hours?|hrs?)", m="(?:minutes?|mins?)", s="(?:seconds?|secs?)", and="\\s+(?:and\\s+)?";
  return new RegExp("(\\d+)\\s*"+h+and+"(\\d+)\\s*"+m+"\\b"                         // 1 hour 30 minutes
    +"|(\\d+)\\s*"+m+and+"(\\d+)\\s*"+s+"\\b"                                      // 1 minute 30 seconds
    +"|("+n+")(?:\\s*(?:[\u2013-]|to)\\s*"+n+")?[\\s-]*("+h+"|"+m+"|"+s+")\\b","gi"); // 1 1/2 hours, 5 to 10 minutes (starts the shorter)
})();
/* Not on the phone: a web app can't ring once Android closes it. */
const onAndroid=/Android/.test(navigator.userAgent);
function parseTimers(txt){
  if(onAndroid) return txt;
  return txt.replace(TIMER_RE,function(all,h1,m1,m2,s2,n,unit){
    const each=unit?{h:3600,m:60,s:1}[unit[0].toLowerCase()]:0;
    const sec=Math.round(h1?h1*3600+m1*60 : m2?m2*60+s2*1 : readNum(plainFractions(n))*each);
    return '<span class="timer" role="button" tabindex="0" onclick="startTimer('+sec+',\''+all.replace(/\s+/g," ")+'\')">'+all+'</span>'; });
}
let TMR={end:0,remain:0,total:0,iv:null,label:"",paused:false,done:false};
let _ac=null, _wake=null;
function primeAudio(){ try{ const AC=window.AudioContext||window.webkitAudioContext; if(!AC) return; if(!_ac) _ac=new AC(); if(_ac.state==="suspended") _ac.resume(); }catch(e){} }
async function acquireWake(){ try{ if("wakeLock" in navigator && !_wake){ _wake=await navigator.wakeLock.request("screen"); if(_wake&&_wake.addEventListener) _wake.addEventListener("release",function(){ _wake=null; }); } }catch(e){} }
function releaseWake(){ try{ if(_wake){ _wake.release(); _wake=null; } }catch(e){} }
function fmtClock(s){ s=Math.max(0,Math.round(s)); const h=Math.floor(s/3600), m=Math.floor((s%3600)/60), ss=s%60, p=n=>(n<10?"0":"")+n; return h>0?(h+":"+p(m)+":"+p(ss)):(m+":"+p(ss)); }
function srAnnounce(msg){ let el=document.getElementById("srLive"); if(!el){ el=document.createElement("div"); el.id="srLive"; el.className="sr-only"; el.setAttribute("aria-live","assertive"); el.setAttribute("aria-atomic","true"); document.body.appendChild(el); } el.textContent=""; setTimeout(function(){ el.textContent=msg; },30); }
function startTimer(sec,label){ if(!sec||sec<=0) return;
  if(TMR.total&&!TMR.done) confirmDialog(`A timer for ${TMR.label} is already set. Replace it with ${label}?`,"Replace",()=>setTimer(sec,label));
  else setTimer(sec,label);
}
function setTimer(sec,label){ clearInterval(TMR.iv);
  primeAudio();                                            // unlock audio during the start tap so the alarm can sound later
  TMR={total:sec, end:Date.now()+sec*1000, remain:sec, label:label||"Timer", paused:false, done:false, iv:null};
  TMR.iv=setInterval(tick,250); acquireWake(); renderTimer(); srAnnounce((label||"Timer")+" started, "+fmtClock(sec));
}
/* Picks up a timer that was going when the phone closed the app. One that ran out meanwhile says so. */
function resumeTimer(t){ clearInterval(TMR.iv);
  TMR={...t,iv:null,done:t.done||(!t.paused&&t.end<=Date.now())};
  if(!TMR.done){ TMR.iv=setInterval(tick,250); window.addEventListener("pointerdown",primeAudio,{once:true}); if(!TMR.paused) acquireWake(); }
  renderTimer();
}
function tick(){ if(!TMR.total||TMR.paused) return;
  const left=(TMR.end-Date.now())/1000;                    // always from the real clock -> immune to background throttling
  TMR.remain=Math.max(0,Math.round(left));
  if(left<=0 && !TMR.done){ TMR.done=true; clearInterval(TMR.iv); TMR.iv=null; beep(); releaseWake(); srAnnounce("Time\u2019s up: "+TMR.label); }
  renderTimer();
}
function pauseTimer(){ if(TMR.done) return;
  if(TMR.paused){ TMR.end=Date.now()+TMR.remain*1000; TMR.paused=false; acquireWake(); }
  else { TMR.remain=Math.max(0,Math.round((TMR.end-Date.now())/1000)); TMR.paused=true; releaseWake(); }
  renderTimer();
}
function stopTimer(){ clearInterval(TMR.iv); releaseWake(); TMR={end:0,remain:0,total:0,iv:null,label:"",paused:false,done:false}; renderTimer(); savePlace(); }
function renderTimer(){ const b=$("#timerBar"); if(!b) return;
  document.body.classList.toggle("timer-on", !!TMR.total);
  if(!TMR.total){ b.className=""; b.innerHTML=""; b.removeAttribute("role"); b.removeAttribute("aria-label"); return; }
  b.setAttribute("role","timer"); b.setAttribute("aria-label",TMR.label);
  /* Between ticks only the clock changes. New buttons four times a second would swallow clicks. */
  const now=[TMR.label,TMR.total,TMR.paused,TMR.done].join("|");
  if(b.innerHTML&&b.dataset.now===now){ b.querySelector(".tclock").textContent=TMR.done?"Time\u2019s up!":fmtClock(TMR.remain); return; }
  const had=b.contains(document.activeElement); b.dataset.now=now;
  b.className="show"+(TMR.done?" done":"");
  b.innerHTML='<span class="tlabel">'+esc(TMR.label)+'</span><span class="tclock">'+(TMR.done?"Time\u2019s up!":fmtClock(TMR.remain))+'</span>'
    +(TMR.done?'<button type="button" class="tbtn" id="tdismiss" aria-label="Dismiss timer">Dismiss</button>':'<button type="button" class="tbtn" id="tpause">'+(TMR.paused?"Resume":"Pause")+'</button><button type="button" class="tbtn" id="tstop" aria-label="Stop timer">Stop</button>');
  const p=b.querySelector("#tpause"); if(p) p.onclick=pauseTimer;
  const st=b.querySelector("#tstop"); if(st) st.onclick=stopTimer;
  const d=b.querySelector("#tdismiss"); if(d) d.onclick=stopTimer;
  if(had) b.querySelector("button").focus({preventScroll:true});
}
function beep(){ try{ primeAudio(); const ac=_ac; if(!ac) return; let t=ac.currentTime;
  for(let k=0;k<3;k++){ const o=ac.createOscillator(),g=ac.createGain(); o.type="sine"; o.frequency.value=880; o.connect(g); g.connect(ac.destination);
    g.gain.setValueAtTime(0.0001,t); g.gain.exponentialRampToValueAtTime(0.28,t+0.02); g.gain.exponentialRampToValueAtTime(0.0001,t+0.35); o.start(t); o.stop(t+0.37); t+=0.5; } }catch(e){} }
document.addEventListener("visibilitychange", function(){ if(!document.hidden && TMR.total && !TMR.done && !TMR.paused){ tick(); acquireWake(); } });
/* ---- custom dropdown: enhance native <select.chevsel> with a styled control ---- */
function enhanceSelects(root){
  closeCsel();
  (root||document).querySelectorAll("select.chevsel:not([data-enh])").forEach(function(sel){
    sel.dataset.enh="1";
    const btn=document.createElement("button"); btn.type="button"; btn.className=sel.className+" csel";
    btn.setAttribute("aria-haspopup","listbox"); btn.setAttribute("aria-expanded","false");
    const lab=document.createElement("span"); lab.className="csel-lab"; btn.appendChild(lab);
    const setLabel=function(){ const o=sel.options[sel.selectedIndex]; lab.textContent=o?o.dataset.short||o.text:""; };
    setLabel(); sel.__setLabel=setLabel; sel.addEventListener("change", setLabel);
    btn.addEventListener("click", function(e){ e.preventDefault(); e.stopPropagation(); openCsel(sel, btn); });
    btn.addEventListener("keydown", function(e){ if(_cselActive&&_cselActive.btn===btn) return; const k=e.key, pr=k&&k.length===1&&/\S/.test(k); if(k==="ArrowDown"||k==="ArrowUp"||k==="Home"||k==="End"||pr){ e.preventDefault(); openCsel(sel,btn); if(pr||k==="Home"||k==="End") _cselKey(e); } });
    linkLabel(sel, btn, lab);
    sel.style.display="none"; sel.parentNode.insertBefore(btn, sel);
  });
}
/* The field's label now names the styled button (and says its current value). */
function linkLabel(field, btn, lab){ const lbl=field.id && document.querySelector('label[for="'+field.id+'"]'); if(!lbl) return;
  if(!lbl.id) lbl.id=field.id+"_lbl"; lab.id=field.id+"_val"; btn.id=field.id+"_btn"; btn.setAttribute("aria-labelledby",lbl.id+" "+lab.id); lbl.htmlFor=btn.id; }
let _cselActive=null;
function _cselHi(i){ if(!_cselActive) return; const A=_cselActive; A.opts.forEach((o,j)=>o.classList.toggle("hl",j===i)); A.hi=i; const el=A.opts[i]; if(el&&el.scrollIntoView) el.scrollIntoView({block:"nearest"}); }
function chooseCsel(i){ if(!_cselActive) return; const sel=_cselActive.sel, b=_cselActive.btn; if(sel.selectedIndex!==i){ sel.selectedIndex=i; sel.dispatchEvent(new Event("change",{bubbles:true})); } if(sel.__setLabel) sel.__setLabel(); closeCsel(); if(b&&b.focus) b.focus(); }
function openCsel(sel, btn){
  if(_cselActive && _cselActive.btn===btn){ closeCsel(); return; }
  closeCsel();
  const pop=document.createElement("div"); pop.className="cselpop"; pop.setAttribute("role","listbox"); const opts=[];
  Array.from(sel.options).forEach(function(o,i){
    const it=document.createElement("div"); it.className="cselopt"+(i===sel.selectedIndex?" sel":""); it.textContent=o.text;
    it.setAttribute("role","option"); it.setAttribute("aria-selected", i===sel.selectedIndex?"true":"false");
    it.addEventListener("click", function(e){ e.stopPropagation(); chooseCsel(i); });
    it.addEventListener("mousemove", function(){ if(_cselActive && _cselActive.hi!==i) _cselHi(i); });
    pop.appendChild(it); opts.push(it);
  });
  document.body.appendChild(pop);
  const r=btn.getBoundingClientRect();
  pop.style.minWidth=r.width+"px";
  const pw=pop.offsetWidth;
  pop.style.left=Math.max(8, Math.min(r.left, window.innerWidth-pw-8))+"px";
  pop.style.top=(r.bottom+4)+"px";
  const below=window.innerHeight-r.bottom-12, above=r.top-12, up=pop.offsetHeight>below&&above>below;
  pop.style.maxHeight=Math.min(290,up?above:below)+"px";       // a short window: scroll the list instead of running off the edge
  if(up) pop.style.top=(r.top-4-pop.offsetHeight)+"px";
  btn.setAttribute("aria-expanded","true");
  _cselActive={pop:pop, btn:btn, sel:sel, opts:opts, hi:-1, buf:"", bufT:null};
  _cselHi(sel.selectedIndex>=0?sel.selectedIndex:0);
  setTimeout(function(){ document.addEventListener("mousedown",_cselOutside,true); document.addEventListener("touchstart",_cselOutside,true); document.addEventListener("keydown",_cselKey,true); },0);
}
function _cselKey(e){
  if(!_cselActive) return; const A=_cselActive, n=A.opts.length, k=e.key;
  if(k==="Escape"){ e.preventDefault(); closeCsel(); A.btn&&A.btn.focus&&A.btn.focus(); return; }
  if(k==="ArrowDown"){ e.preventDefault(); _cselHi(((A.hi<0?-1:A.hi)+1)%n); return; }
  if(k==="ArrowUp"){ e.preventDefault(); _cselHi(((A.hi<0?0:A.hi)-1+n)%n); return; }
  if(k==="Home"){ e.preventDefault(); _cselHi(0); return; }
  if(k==="End"){ e.preventDefault(); _cselHi(n-1); return; }
  if(k==="Enter"||k==="Tab"){ e.preventDefault(); if(A.hi>=0) chooseCsel(A.hi); return; }
  if(k && k.length===1 && /\S/.test(k)){                    // type-to-jump (like a native dropdown)
    e.preventDefault();
    clearTimeout(A.bufT); A.buf+=k.toLowerCase(); A.bufT=setTimeout(function(){ if(_cselActive) _cselActive.buf=""; },800);
    const single=A.buf.length===1; let match=-1;
    for(let step=0; step<n; step++){ const idx=single?((A.hi+1+step)%n):step; if((A.sel.options[idx].text||"").toLowerCase().startsWith(A.buf)){ match=idx; break; } }
    if(match<0 && single){ for(let idx=0; idx<n; idx++){ if((A.sel.options[idx].text||"").toLowerCase().startsWith(A.buf)){ match=idx; break; } } }
    if(match>=0) _cselHi(match);
  }
}
function _cselOutside(e){ if(_cselActive && !_cselActive.pop.contains(e.target) && !_cselActive.btn.contains(e.target)) closeCsel(); }
function closeCsel(){ if(_cselActive){ clearTimeout(_cselActive.bufT); if(_cselActive.btn) _cselActive.btn.setAttribute("aria-expanded","false"); _cselActive.pop.remove(); _cselActive=null; document.removeEventListener("mousedown",_cselOutside,true); document.removeEventListener("touchstart",_cselOutside,true); document.removeEventListener("keydown",_cselKey,true); } }
window.addEventListener("scroll", function(e){ if(_cselActive && e.target===_cselActive.pop) return; closeCsel(); }, true);
window.addEventListener("resize", closeCsel);
/* ---- custom calendar: enhance native date inputs with a styled picker ---- */
const MONTHS=["January","February","March","April","May","June","July","August","September","October","November","December"];
const CAL_ICON='<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>';
function isoOf(d){ return d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0"); }
function enhanceDates(root){
  closeCal();
  (root||document).querySelectorAll('input[type="date"]:not([data-enh])').forEach(function(inp){
    inp.dataset.enh="1";
    const btn=document.createElement("button"); btn.type="button"; btn.className="cdate";
    const lab=document.createElement("span"); lab.className="cdate-lab"; btn.appendChild(lab);
    const ic=document.createElement("span"); ic.className="cdate-ic"; ic.innerHTML=CAL_ICON; btn.appendChild(ic);
    const setLabel=function(){ const has=!!inp.value; lab.textContent=has?fmtDate(inp.value):"Pick a date"; lab.classList.toggle("ph",!has); };
    setLabel(); inp.__setLabel=setLabel; inp.addEventListener("change", setLabel);
    btn.setAttribute("aria-haspopup","dialog"); btn.setAttribute("aria-expanded","false");
    btn.addEventListener("click", function(e){ e.preventDefault(); e.stopPropagation(); openCal(inp, btn); });
    btn.addEventListener("keydown", function(e){ if(_calActive&&_calActive.inp===inp) return; if(e.key==="ArrowDown"||e.key==="ArrowUp"||e.key==="Enter"||e.key===" "){ e.preventDefault(); openCal(inp,btn); } });
    linkLabel(inp, btn, lab);
    inp.style.display="none"; inp.parentNode.insertBefore(btn, inp);
  });
}
let _calActive=null;
function openCal(inp, btn){
  if(_calActive && _calActive.inp===inp){ closeCal(); return; }
  closeCal();
  const base=inp.value?new Date(inp.value+"T00:00:00"):new Date();
  let vy=base.getFullYear(), vm=base.getMonth(), view="day", ydec=vy-(vy%12);
  let fISO=isoOf(base), fMon=vm, fYear=vy;                       // keyboard focus per view
  const MON3=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  const now=new Date(), tY=now.getFullYear(), tM=now.getMonth(), tISO=isoOf(now);
  const pop=document.createElement("div"); pop.className="calpop"; pop.setAttribute("role","dialog");
  function place(){ const r=btn.getBoundingClientRect(), w=284; pop.style.width=w+"px"; pop.style.left=Math.max(8,Math.min(r.left,window.innerWidth-w-8))+"px"; const ph=pop.offsetHeight, last=window.innerHeight-8-ph; pop.style.top=(r.bottom+4<=last?r.bottom+4:r.top-4-ph>8?r.top-4-ph:Math.max(8,last))+"px"; }   // a short window: over the field instead of off the edge
  function head(title){ return '<div class="calhead"><button type="button" class="calnav" data-nav="-1" title="Previous">‹</button>'+title+'<button type="button" class="calnav" data-nav="1" title="Next">›</button></div>'; }
  function drawDays(){
    const s2=new Date(vy,vm,1).getDay(), dim=new Date(vy,vm+1,0).getDate();
    let h=head('<button type="button" class="caltitle" data-view="month" title="Pick month / year">'+MONTHS[vm]+' '+vy+'</button>');
    h+='<div class="calgrid caldow">'+["S","M","T","W","T","F","S"].map(function(d){return '<div class="caldow-c">'+d+'</div>';}).join("")+'</div><div class="calgrid">';
    for(let d=1;d<=dim;d++){ const iso=isoOf(new Date(vy,vm,d)); const st=(d===1&&s2>0)?' style="grid-column:'+(s2+1)+'"':''; h+='<div class="calcell'+(inp.value===iso?' sel':'')+(iso===tISO?' today':'')+(iso===fISO?' hl':'')+'" data-iso="'+iso+'"'+st+'>'+d+'</div>'; }
    h+='</div><div class="calfoot"><button type="button" class="linkbtn" data-act="clear">Clear</button><button type="button" class="linkbtn" data-act="today">Today</button></div>';
    return h;
  }
  function drawMonths(){
    let h=head('<button type="button" class="caltitle" data-view="year" title="Pick year">'+vy+'</button>');
    h+='<div class="calgrid3">';
    for(let m=0;m<12;m++){ h+='<div class="calbig'+(m===vm?' sel':'')+((vy===tY&&m===tM)?' today':'')+(m===fMon?' hl':'')+'" data-month="'+m+'">'+MON3[m]+'</div>'; }
    return h+'</div>';
  }
  function drawYears(){
    let h=head('<div class="caltitle caltitle-static">'+ydec+' – '+(ydec+11)+'</div>');
    h+='<div class="calgrid3">';
    for(let i=0;i<12;i++){ const y=ydec+i; h+='<div class="calbig'+(y===vy?' sel':'')+((y===tY)?' today':'')+(y===fYear?' hl':'')+'" data-year="'+y+'">'+y+'</div>'; }
    return h+'</div>';
  }
  function draw(){ pop.innerHTML = view==="day"?drawDays() : view==="month"?drawMonths() : drawYears(); const el=pop.querySelector(".hl"); if(el&&el.scrollIntoView) el.scrollIntoView({block:"nearest"}); }
  function commit(){ inp.dispatchEvent(new Event("change",{bubbles:true})); if(inp.__setLabel) inp.__setLabel(); closeCal(); if(btn&&btn.focus) btn.focus(); }
  function onKey(e){
    if(!_calActive) return; const k=e.key;
    if(k==="Escape"){ e.preventDefault(); closeCal(); if(btn&&btn.focus) btn.focus(); return; }
    if(view==="day"){
      let d=new Date(fISO+"T00:00:00"), handled=true;
      if(k==="ArrowLeft") d.setDate(d.getDate()-1);
      else if(k==="ArrowRight") d.setDate(d.getDate()+1);
      else if(k==="ArrowUp") d.setDate(d.getDate()-7);
      else if(k==="ArrowDown") d.setDate(d.getDate()+7);
      else if(k==="PageUp") d.setMonth(d.getMonth()-1);
      else if(k==="PageDown") d.setMonth(d.getMonth()+1);
      else if(k==="Home") d=new Date(d.getFullYear(), d.getMonth(), 1);
      else if(k==="End") d=new Date(d.getFullYear(), d.getMonth()+1, 0);
      else if(k==="Enter"||k===" "){ e.preventDefault(); inp.value=fISO; commit(); return; }
      else handled=false;
      if(handled){ e.preventDefault(); fISO=isoOf(d); vy=d.getFullYear(); vm=d.getMonth(); draw(); place(); }
      return;
    }
    if(view==="month"){
      let handled=true;
      if(k==="ArrowLeft") fMon=(fMon+11)%12;
      else if(k==="ArrowRight") fMon=(fMon+1)%12;
      else if(k==="ArrowUp") fMon=(fMon+9)%12;
      else if(k==="ArrowDown") fMon=(fMon+3)%12;
      else if(k==="Enter"||k===" "){ e.preventDefault(); vm=fMon; const dim=new Date(vy,vm+1,0).getDate(); fISO=isoOf(new Date(vy,vm,Math.min(new Date(fISO+"T00:00:00").getDate(),dim))); view="day"; draw(); place(); return; }
      else handled=false;
      if(handled){ e.preventDefault(); draw(); place(); }
      return;
    }
    let handled=true;
    if(k==="ArrowLeft") fYear--;
    else if(k==="ArrowRight") fYear++;
    else if(k==="ArrowUp") fYear-=3;
    else if(k==="ArrowDown") fYear+=3;
    else if(k==="Enter"||k===" "){ e.preventDefault(); vy=fYear; fMon=vm; view="month"; ydec=vy-(vy%12); draw(); place(); return; }
    else handled=false;
    if(handled){ e.preventDefault(); if(fYear<ydec||fYear>ydec+11) ydec=fYear-(fYear%12); draw(); place(); }
  }
  draw(); document.body.appendChild(pop); place();
  btn.setAttribute("aria-expanded","true");
  pop.addEventListener("click", function(e){
    const nav=e.target.closest(".calnav");
    if(nav){ const d=parseInt(nav.dataset.nav,10);
      if(view==="day"){ vm+=d; if(vm<0){vm=11;vy--;} if(vm>11){vm=0;vy++;} const dim=new Date(vy,vm+1,0).getDate(); fISO=isoOf(new Date(vy,vm,Math.min(new Date(fISO+"T00:00:00").getDate(),dim))); }
      else if(view==="month"){ vy+=d; }
      else { ydec+=d*12; }
      draw(); place(); return; }
    const vv=e.target.closest("[data-view]");
    if(vv){ if(vv.dataset.view==="month"){ view="month"; fMon=vm; } else { view="year"; fYear=vy; ydec=vy-(vy%12); } draw(); place(); return; }
    const mm=e.target.closest("[data-month]"); if(mm){ vm=parseInt(mm.dataset.month,10); view="day"; draw(); place(); return; }
    const yy=e.target.closest("[data-year]"); if(yy){ vy=parseInt(yy.dataset.year,10); view="month"; fMon=vm; draw(); place(); return; }
    const act=e.target.closest("[data-act]"); if(act){ inp.value=(act.dataset.act==="today")?isoOf(new Date()):""; commit(); return; }
    const cell=e.target.closest(".calcell[data-iso]"); if(cell){ inp.value=cell.dataset.iso; commit(); }
  });
  _calActive={pop:pop, inp:inp, btn:btn, onKey:onKey};
  setTimeout(function(){ document.addEventListener("mousedown",_calOutside,true); document.addEventListener("touchstart",_calOutside,true); document.addEventListener("keydown",onKey,true); },0);
}
function _calOutside(e){ if(_calActive && !_calActive.pop.contains(e.target) && !_calActive.btn.contains(e.target)) closeCal(); }
function closeCal(){ if(_calActive){ const b=_calActive.btn; if(b) b.setAttribute("aria-expanded","false"); if(_calActive.onKey) document.removeEventListener("keydown",_calActive.onKey,true); _calActive.pop.remove(); _calActive=null; document.removeEventListener("mousedown",_calOutside,true); document.removeEventListener("touchstart",_calOutside,true); } }
window.addEventListener("scroll", function(e){ if(_calActive && e.target===_calActive.pop) return; closeCal(); }, true);
window.addEventListener("resize", closeCal);
/* ---- the app window's size (PC app window only) ----
   It first opens in the middle of the screen at 1200 x 960, the same as MinTools. After that
   it opens where it was left. A phone (touch screen) or a normal tab is skipped. */
(function sizeAppWindow() {
  if (!window.matchMedia || !matchMedia('(pointer: fine)').matches) return;
  const appWindow = matchMedia('(display-mode: standalone)');
  // Installing turns the open tab into the app window without reloading the page, and that
  // window copies the browser window's size, maximized or not.
  if (appWindow.matches) start();
  else appWindow.addEventListener('change', () => setTimeout(() => { if (appWindow.matches) start(); }, 300), { once: true });

  function start() {
    const KEY = 'minkitchen-app-window', s = window.screen;
    const maximized = () => window.outerWidth >= s.availWidth && window.outerHeight >= s.availHeight;

    function firstSize() {
      // Windows counts an invisible edge around a window as part of it: all but 1px of the frame.
      const edge = Math.min(7, Math.max(0, (window.outerWidth - window.innerWidth) / 2 - 1));
      return { w: 1200 + 2 * edge, h: 960 + edge };
    }
    function place(b) {
      const left = s.availLeft || 0, top = s.availTop || 0;
      const w = Math.min(b.w, s.availWidth), h = Math.min(b.h, s.availHeight);
      // Centered the first time, or if it would land off every screen (a monitor was unplugged).
      const onScreen = b.x + w > left + 100 && b.x < left + s.availWidth - 100 &&
                       b.y >= top - 20 && b.y < top + s.availHeight - 100;
      window.resizeTo(w, h);
      window.moveTo(onScreen ? b.x : Math.round(left + (s.availWidth - w) / 2),
                    onScreen ? b.y : Math.round(top + (s.availHeight - h) / 2));
    }

    // `max` means it was maximized after it opened, not by Chrome.
    let box = null, placed = false, last = '';
    try { box = JSON.parse(localStorage.getItem(KEY)); } catch (_) {}
    try {
      if (!sessionStorage.getItem(KEY)) {
        if (!box) { placed = !maximized(); place(firstSize()); }
        else if (!box.max || !maximized()) place(box);
      }
      sessionStorage.setItem(KEY, '1');
    } catch (_) { return; /* storage blocked: the window just opens at Chrome's size */ }

    function save() {
      if (maximized()) {
        if (!box) return;
        box.max = true;
      } else if (!box && !placed) {
        // It opened maximized, where a page can't always set the size. Now it can.
        placed = true;
        place(firstSize());
        return;
      } else {
        if (window.outerWidth < 200 || window.outerHeight < 200) return;
        box = { x: window.screenX, y: window.screenY, w: window.outerWidth, h: window.outerHeight };
      }
      const text = JSON.stringify(box);
      if (text === last) return;
      last = text;
      try { localStorage.setItem(KEY, text); } catch (_) {}
    }
    // Checked on a timer, because moving a window fires no event, and because a window that's
    // closing reports itself smaller than it was, so saving then would shrink it every time.
    setInterval(save, 500);
  }
})();
boot();
