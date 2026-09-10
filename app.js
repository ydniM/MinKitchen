/* ============================ ICONS (inline SVG) ============================ */
const SVG=(p,extra="")=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ${extra}>${p}</svg>`;
const ICONS={
  prepped: SVG('<path d="M8.5 3.5c-.7 1 .7 1.8 0 2.8"/><path d="M12 3c-.7 1 .7 1.8 0 2.8"/><path d="M15.5 3.5c-.7 1 .7 1.8 0 2.8"/><path d="M3 10.5h18a9 9 0 0 1-18 0z"/>'),
  inventory: SVG('<rect x="6" y="2.5" width="12" height="19" rx="2.4"/><path d="M6 10.2h12"/><path d="M9 5.4v2"/><path d="M9 12.6v2.4"/>'),
  recipes: SVG('<path d="M12 6.6C10.4 5.5 8 5 5.4 5H3v13h2.4c2.6 0 5 .5 6.6 1.6"/><path d="M12 6.6C13.6 5.5 16 5 18.6 5H21v13h-2.4c-2.6 0-5 .5-6.6 1.6"/><path d="M12 6.6v13"/>'),
  make: SVG('<circle cx="10" cy="14" r="5.6"/><path d="M15.4 10.6 21.5 6"/>'),
  restock: SVG('<circle cx="9.5" cy="20" r="1.3" fill="currentColor" stroke="none"/><circle cx="17" cy="20" r="1.3" fill="currentColor" stroke="none"/><path d="M3 4h2.2l2.3 11.1a1.2 1.2 0 0 0 1.2 1h8a1.2 1.2 0 0 0 1.2-.95L20.5 8H6.2"/>'),
  search: SVG('<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>'),
  plus: SVG('<path d="M12 5v14M5 12h14"/>'),
  menu: SVG('<circle cx="12" cy="5" r="1.7" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.7" fill="currentColor" stroke="none"/><circle cx="12" cy="19" r="1.7" fill="currentColor" stroke="none"/>'),
  check: SVG('<path d="M20 6 9 17l-5-5"/>'),
  x: SVG('<path d="M18 6 6 18M6 6l12 12"/>'),
};

/* ============================ CONSTANTS ============================ */
const LOCATIONS = ["Fridge","Freezer","Pantry"];
const INV_CATS = ["Protein","Vegetable","Fruit","Dairy","Grain/Starch","Oils & Fats","Baking","Sauce/Condiment","Canned & Jarred","Frozen","Herbs & Spices","Nuts & Seeds","Beverage","Other"];
const REC_CATS = ["Main","Side","Rice/Grain","Pasta","Noodles","Curry","Soup","Salad","Breakfast","Snack","Dessert","Sauce","Other"];
const UNITS = ["","count","lb","oz","g","cup","fl oz","tbsp","tsp","can","jar","bag","box","bunch","package","mL"];
const GRAD={
  lavender:"linear-gradient(150deg,#ece7fb,#f4e6f8)", pink:"linear-gradient(150deg,#fce1ef,#fbe6f2)",
  rose:"linear-gradient(150deg,#fddfe4,#fce3ea)", peach:"linear-gradient(150deg,#fdead9,#fce4de)",
  amber:"linear-gradient(150deg,#f6ecc9,#f9efd4)", lime:"linear-gradient(150deg,#eef6d1,#f2f8db)",
  green:"linear-gradient(150deg,#dbf0d5,#e6f4e0)", mint:"linear-gradient(150deg,#d6f1ea,#e3f6ee)",
  teal:"linear-gradient(150deg,#d2eef2,#e0f3f5)", sky:"linear-gradient(150deg,#dcecfd,#e8f2fd)",
  blue:"linear-gradient(150deg,#dde3fb,#e7ecfd)", peri:"linear-gradient(150deg,#e4e3fc,#eee7fb)",
  tan:"linear-gradient(150deg,#efe5d4,#f4ecdf)", neutral:"linear-gradient(150deg,#eeeaf2,#f3eff5)"
};
const CAT_TINT={
  "Protein":GRAD.rose,"Vegetable":GRAD.green,"Fruit":GRAD.peach,"Dairy":GRAD.blue,"Grain/Starch":GRAD.amber,
  "Oils & Fats":GRAD.lime,"Baking":GRAD.pink,"Sauce/Condiment":GRAD.lavender,"Canned & Jarred":GRAD.teal,
  "Frozen":GRAD.sky,"Herbs & Spices":GRAD.mint,"Nuts & Seeds":GRAD.tan,"Beverage":GRAD.peri,"Other":GRAD.neutral,
  "Main":GRAD.peri,"Side":GRAD.mint,"Rice/Grain":GRAD.amber,"Pasta":GRAD.peach,"Noodles":GRAD.lime,
  "Curry":GRAD.rose,"Soup":GRAD.sky,"Salad":GRAD.green,"Breakfast":GRAD.peach,"Snack":GRAD.lavender,
  "Dessert":GRAD.pink,"Sauce":GRAD.teal,
  "Fridge":GRAD.sky,"Freezer":GRAD.teal,"Pantry":GRAD.amber
};
function tint(key){return CAT_TINT[key]||GRAD.neutral;}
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
  ["red lentils",200],["green lentils",192],["lentils",192],["dal",192],["chickpeas",200],["chana",200],["black beans",190],["beans",190],
  ["panko",60],["breadcrumbs",108],["shredded coconut",80],
  ["honey",340],["maple syrup",322],["peanut butter",258],
  ["butter",227],["ghee",208],["olive oil",216],["avocado oil",216],["coconut oil",218],["vegetable oil",218],["oil",216],
  ["coconut milk",240],["milk",240],["yogurt",245],["water",236],["heavy cream",238],["cream",238],
  ["cashews",130],["cashew",130],["almonds",143],["walnuts",117],["pecans",99],["peanuts",146],["pine nuts",135],["pistachios",123],["nuts",130],
  ["raisins",145],["dates",147],["cranberries",120],["shredded cheese",113],["parmesan",100],["frozen peas",140],["peas",140],["corn",165],["chocolate chips",170],["sesame seeds",144],["flaxseed",168],["chia",163],
  ["garam masala",108],["chili powder",112],["kashmiri chili",95],["red chili",95],["chilli",95],["cumin",100],["coriander",78],["turmeric",130],["paprika",108],["cinnamon",125],["cardamom",90],["cloves",96],["clove",96],["mustard",150],["fennel",90],["black pepper",118],["nutmeg",112],["bay leaf",18],["asafoetida",120],["hing",120],["kasuri methi",30],["methi",30],["fenugreek",120],["curry leaves",20],["ground ginger",84],["cayenne",112],["spice",100],
];
let LOOKUP={}, openRecipeId=null; const _lkPending={};
function requestLookup(name){ const k=norm(name); if(!k||LOOKUP[k]||_lkPending[k]) return; _lkPending[k]=1;
  fetch("lookup?q="+encodeURIComponent(name),{cache:"no-store"}).then(r=>r.json()).then(function(d){ delete _lkPending[k]; if(d && !d.error){ LOOKUP[k]=d; scheduleLookupRender(); } }).catch(function(){ delete _lkPending[k]; }); }
function loadLookups(){ fetch("lookups",{cache:"no-store"}).then(r=>r.json()).then(function(c){ if(c&&typeof c==="object"){ let any=false; Object.keys(c).forEach(function(k){ if(c[k]&&!c[k].error){ LOOKUP[k]=c[k]; any=true; } }); if(any) scheduleLookupRender(); } }).catch(function(){}); }
let _lkT; function scheduleLookupRender(){ clearTimeout(_lkT); _lkT=setTimeout(function(){ try{ render(); }catch(e){} if(openRecipeId){ const r=DB.recipes.find(x=>x.id===openRecipeId); const w=document.getElementById("nutWrap"); if(r&&w) w.innerHTML=nutPanelHTML(r); } if(cookOpen && cookDraft){ let ch=false; cookDraft.rows.forEach(function(row){ row.alts.forEach(function(a){ a.parts.forEach(function(p){ if(!p.edited && p.raw){ const g=deductGuess(p.raw,invByName(p.name)||{name:p.name,unit:p.unit}); if(g!==p.use){ p.use=g; ch=true; } } }); }); }); if(ch) renderCook(); } }, 350); }
function autoDensity(name){ const n=norm(name); if(!n) return null;
  if(LOOKUP[n] && LOOKUP[n].density!=null) return LOOKUP[n].density;
  let best=null,len=-1;
  for(const [k,gpc] of DENSITY_G_PER_CUP){ if(n.includes(k)&&k.length>len){best=gpc;len=k.length;} }
  return best==null?null:best/236.588; }
const NAV=[["prepped","Prepped","#6c6cf2"],["inventory","Inventory","#2fb6c7"],["recipes","Recipes","#8bc53f"],["restock","Restock","#ec5f9e"]];

/* ============================ DATA (server-backed) ============================ */
let DB=null;
async function boot(){
  try{
    const r=await fetch("data",{cache:"no-store"}); if(!r.ok) throw 0;
    DB=await r.json(); ensureIds();
    document.getElementById("cover").style.display="none";
    initChrome(); render(); loadLookups();
  }catch(e){ showConnError(); }
}
function ensureIds(){
  ["prepped","inventory","recipes"].forEach(k=>{ (DB[k]||(DB[k]=[])).forEach(x=>{ if(!x.id)x.id=uid(); }); });
  DB.inventory.forEach(i=>{ if(i.startQty===undefined) i.startQty=num(i.qty); });
  DB.prepped.forEach(p=>{ if(p.startServings===undefined) p.startServings=num(p.servings); });
  DB.recipes.forEach(r=>{
    if(!r.sections) r.sections=[{title:"", items:(r.ingredients||[]).map(x=>({alts:[{parts:[{name:x.name||"",amount:x.amount||"",prep:""}]}]}))}];
    delete r.ingredients;
    (r.sections||[]).forEach(sec=>(sec.items||[]).forEach(it=>{ (it.alts||[]).forEach((a,ai)=>{ if(a && !a.parts) it.alts[ai]={parts:[{name:a.name||"",amount:a.amount||"",prep:a.prep||""}]}; }); }));
  });
}
let saveTimer=null,saving=false,dirty=false;
function save(){ dirty=true; clearTimeout(saveTimer); saveTimer=setTimeout(flush,250); }
async function flush(){
  if(saving) return; saving=true; dirty=false;
  try{ const r=await fetch("data",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(DB)}); if(!r.ok) throw 0; }
  catch(e){ dirty=true; toast("Couldn't save — is the server running?"); }
  saving=false; if(dirty) flush();
}
function showConnError(){
  document.getElementById("cover").innerHTML=`<div class="box">
    <div style="color:var(--accent);width:56px;height:56px;margin:0 auto 14px">${ICONS.prepped}</div>
    <h2>Can't reach your kitchen</h2>
    <p>Start the app by running <b>Mindy's Kitchen</b> (server.py) on your PC, then open the web address it prints (on this device it's usually <code>http://localhost:8765</code>).</p>
    <div class="btnrow"><button class="btn primary" onclick="location.reload()">Try again</button></div>
  </div>`;
}
function uid(){ return Date.now().toString(36)+Math.random().toString(36).slice(2,7); }

/* ============================ HELPERS ============================ */
const $=(s,r=document)=>r.querySelector(s);
const norm=s=>(s||"").toString().trim().toLowerCase();
const num=v=>{ const n=parseFloat(v); return isNaN(n)?0:n; };
function daysUntil(dateStr){ if(!dateStr) return null; const d=new Date(dateStr+"T00:00:00"); if(isNaN(d)) return null;
  const t=new Date(); t.setHours(0,0,0,0); return Math.round((d-t)/86400000); }
function freshness(bestBy){ const dd=daysUntil(bestBy); if(dd===null) return null;
  if(dd<0) return {t:"EXPIRED",c:"out"}; if(dd<=3) return {t:"USE SOON",c:"low"}; return {t:"FRESH",c:"ok"}; }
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
  if(has("lemon juice","lime juice")) return "Sauce/Condiment";
  if(has("peanut butter","almond butter","cashew","almond","peanut","walnut","pecan","pistachio","flaxseed","flax","chia","sesame seed","sunflower seed","pumpkin seed","hemp seed","pine nut","nuts","seeds")) return "Nuts & Seeds";
  if(has("ghee","olive oil","avocado oil","vegetable oil","canola","sesame oil","coconut oil","cooking spray"," pam","pam ","lard","shortening","margarine")) return "Oils & Fats";
  if(has("butter") && !has("buttermilk","peanut","almond")) return "Oils & Fats";
  if(has("flour","sugar","baking soda","baking powder","corn starch","cornstarch","yeast","cocoa","vanilla","molasses","powdered","icing","sprinkles","food coloring","milk powder","condensed milk","chocolate chip","brown sugar")) return "Baking";
  if(has("salt","black pepper","peppercorn","cumin","paprika","turmeric","coriander","masala","curry powder","chili powder","cinnamon","oregano","basil","thyme","rosemary","bay leaf","fenugreek","cardamom","clove","nutmeg","garam","seasoning","spice","dried ")) return "Herbs & Spices";
  if(has("canned","can of","jar of","crushed tomato","tomato paste","tomato sauce","beans","chickpea","coconut milk","broth","stock","kimchi","olives","pickle")) return "Canned & Jarred";
  if(has("sauce","ketchup","mustard","mayo","mayonnaise","sriracha","aioli","soy sauce","fish sauce","worcestershire","vinegar","salsa","dressing","hoisin","teriyaki","gochujang","relish","syrup")) return "Sauce/Condiment";
  if(has("milk","cheese","yogurt","cream","paneer","kefir")) return "Dairy";
  if(has("chicken","beef","pork","turkey","lamb","bacon","sausage","tofu","tempeh"," egg","eggs","salmon","tuna","shrimp","seitan","ground ")) return "Protein";
  if(has("frozen")) return "Frozen";
  if(has("juice","soda","cola","shake","coffee","tea","kombucha","lemonade","sparkling","beer","wine")) return "Beverage";
  if(has("rice","pasta","noodle","quinoa","bread","oats","oatmeal","tortilla","couscous","barley","cereal","cracker","potato")) return "Grain/Starch";
  if(has("apple","banana","berry","berries","grape","orange","mango","lemon","lime","peach","pear","melon","pineapple","fruit")) return "Fruit";
  if(has("onion","pepper","carrot","zucchini","broccoli","spinach","lettuce","tomato","cucumber","garlic","ginger","celery","mushroom","cabbage","kale","cauliflower","corn","peas","sprout","veggie","vegetable")) return "Vegetable";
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
  if(cat && !cat.dataset.userset && g) cat.value=g;
  if(loc && !loc.dataset.userset){ const lg=guessLocation((cat?cat.value:g)||g, v); if(lg) loc.value=lg; }
  updateConvHint();
}
function updateConvHint(){
  const el=document.getElementById("c_hint"); if(!el) return;
  const name=((document.getElementById("i_name")||{}).value||"").trim();
  const d=autoDensity(name);
  if(d) el.innerHTML="Auto: ~"+Math.round(d*236.588)+" g/cup";
  else el.innerHTML="";
}
/* Parse a recipe amount like "1.5 rice-cups" or "2 lb" into {n, unit}. */
function parseAmt(s){ if(!s) return null; const m=String(s).trim().match(/^(\d+(?:[.,]\d+)?|\d+\/\d+)\s*(.*)$/); if(!m) return null;
  let n; if(m[1].includes("/")){ const p=m[1].split("/"); n=parseFloat(p[0])/parseFloat(p[1]); } else n=parseFloat(m[1].replace(",",".")); 
  return {n:isNaN(n)?null:n, unit:(m[2]||"").trim().toLowerCase()}; }
function normUnit(u){ u=(u||"").toLowerCase().trim(); if(/^fl\.?\s*oz|fluid ounce/.test(u)) return "floz"; u=u.replace(/s$/,""); const map={tablespoon:"tbsp",teaspoon:"tsp",pound:"lb",lbs:"lb",ounce:"oz",gram:"g",gramme:"g",milliliter:"ml",millilitre:"ml"}; return map[u]||u; }
/* How much to subtract from inventory when this recipe is cooked. */
function deductGuess(recipeAmt, inv){
  const p=parseAmt(recipeAmt);
  if(!p||p.n==null) return 1;                          // no amount given -> assume 1 of the item's unit
  const ru=(p.unit&&p.unit.trim())?p.unit:inv.unit;    // no recipe unit -> use inventory's unit
  let v=convertFor(p.n, ru, inv.unit, inv);
  if(v==null){                                         // volume<->weight but no density known yet: rough estimate (user can adjust; refines when the online lookup lands)
    const A=toBase(p.n, ru), B=toBase(1, inv.unit||"");
    if(A.dim==="v"&&B.dim==="w") v=(A.v*0.5)/B.v;
    else if(A.dim==="w"&&B.dim==="v") v=(A.v/0.5)/B.v;
  }
  return v==null?0:Math.round(v*1000)/1000;
}
function esc(s){ return (s||"").toString().replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }
function fmtQty(q){ const n=num(q); return Number.isInteger(n)?n:parseFloat(n.toFixed(2)); }
function fmtDate(iso){ if(!iso) return ""; const d=new Date(iso+"T00:00:00"); if(isNaN(d)) return iso; return d.toLocaleDateString(undefined,{month:"short",day:"numeric",year:"numeric"}); }
/* Scale a free-text amount ("1.5 rice-cups", "2 tbsp", "1 1/2 cup") by a factor. */
function scaleAmount(s,f){
  if(!s || f===1) return s;
  const m=String(s).match(/^\s*(\d+\s+\d+\/\d+|\d+\/\d+|\d+(?:\.\d+)?)/);
  if(!m) return s;
  const t=m[1].trim(); let n;
  if(/\s/.test(t)){ const[w,fr]=t.split(/\s+/); const[a,b]=fr.split("/"); n=parseFloat(w)+parseFloat(a)/parseFloat(b); }
  else if(t.includes("/")){ const[a,b]=t.split("/"); n=parseFloat(a)/parseFloat(b); }
  else n=parseFloat(t);
  if(isNaN(n)||!isFinite(n)) return s;
  const v=Math.round(n*f*100)/100;
  return String(v)+s.slice(m[0].length);
}
function invByName(name){ const k=norm(name); return DB.inventory.find(i=>norm(i.name)===k); }
/* Display an ingredient amount, scaled; if it's a bare number, borrow the unit from inventory. */
function showAmount(a,factor){
  if(!a.amount || !a.amount.trim()) return "";
  let s=scaleAmount(a.amount,factor);
  const p=parseAmt(a.amount);
  if(p && p.n!=null && !(p.unit && p.unit.trim())){ const inv=invByName(a.name); if(inv && inv.unit) s=s+" "+inv.unit; }
  return s;
}
/* convert a qty+unit to a comparable base; weights->grams, volumes->ml, else keyed by the unit itself */
function toBase(q,unit){
  const u=normUnit(unit);
  const W={g:1,kg:1000,oz:28.3495,lb:453.592};
  const V={ml:1,l:1000,tsp:4.92892,tbsp:14.7868,cup:236.588,floz:29.5735};
  if(W[u]!=null) return {dim:"w",v:q*W[u]};
  if(V[u]!=null) return {dim:"v",v:q*V[u]};
  return {dim:"u:"+u,v:q};   // discrete/unknown unit: only comparable to the same unit
}
/* An item can carry a volume<->weight equivalence (e.g. rice: 1 cup = 205 g).
   Returns grams-per-ml for that item, or null. */
function itemDensity(inv){
  const c=inv&&inv.conv;
  if(c){
    const A=toBase(num(c.an),c.au), B=toBase(num(c.bn),c.bu);
    let vol,wt;
    if(A.dim==="v"&&B.dim==="w"){vol=A.v;wt=B.v;}
    else if(A.dim==="w"&&B.dim==="v"){wt=A.v;vol=B.v;}
    if(vol>0&&wt>0) return wt/vol;          // manual override
  }
  return autoDensity(inv&&inv.name);        // else known-ingredient density by name
}
/* Convert quantity q from fromU into toU for a given inventory item.
   Same dimension -> direct; volume<->weight -> uses the item's density if set; else null. */
function convertFor(q, fromU, toU, inv){
  const A=toBase(q,fromU), B=toBase(1,toU);
  if(A.dim===B.dim) return A.v/B.v;
  const d=itemDensity(inv); if(d==null) return null;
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
 ["tofu",76,8,1.9,4.8,0.9,0.6,0.7,7],["paneer",265,18,1.2,21,0,1.2,13,18],["egg",155,13,1.1,11,0,1.1,3.3,124],
 ["red lentils",352,24,63,1,11,2,0.1,6],["lentils",352,24,63,1,11,2,0.1,6],["dal",352,24,63,1,11,2,0.1,6],["chickpeas",378,20,63,6,12,11,0.6,24],["chana",378,20,63,6,12,11,0.6,24],["black beans",341,21,63,1.4,15,2,0.1,5],["beans",333,21,60,1.2,15,2,0.1,5],
 ["basmati rice",356,7,79,0.9,1.3,0.1,0.2,5],["jasmine rice",356,7,80,0.6,1.3,0.1,0.2,5],["brown rice",362,7,76,2.7,3.5,0.7,0.5,5],["rice",358,7,79,0.9,1.3,0.1,0.2,5],
 ["pasta",371,13,75,1.5,3,2.7,0.3,6],["noodles",360,12,72,2,3,1,0.4,6],["bread",265,9,49,3.2,2.7,5,0.7,491],["all-purpose flour",364,10,76,1,2.7,0.3,0.2,2],["chickpea flour",387,22,58,7,11,3,0.7,64],["besan",387,22,58,7,11,3,0.7,64],["flour",364,10,76,1,2.7,0.3,0.2,2],
 ["rolled oats",389,17,66,7,10,1,1.2,2],["oats",389,17,66,7,10,1,1.2,2],["quinoa",368,14,64,6,7,0,0.7,5],["couscous",376,13,77,0.6,5,0,0.1,10],["cornmeal",370,7,79,1.7,7,0.6,0.2,35],["corn starch",381,0.3,91,0.1,1,0,0,9],["cornstarch",381,0.3,91,0.1,1,0,0,9],["breadcrumbs",395,13,72,5,4,6,1,700],["panko",370,12,73,3,3,3,0.5,600],["tortilla",310,8,52,8,3,1,2,600],
 ["butter",717,0.9,0.1,81,0,0.1,51,11],["ghee",900,0,0,100,0,0,62,0],["olive oil",884,0,0,100,0,0,14,2],["avocado oil",884,0,0,100,0,0,12,0],["coconut oil",862,0,0,100,0,0,87,0],["vegetable oil",884,0,0,100,0,0,15,0],["oil",884,0,0,100,0,0,14,0],
 ["heavy cream",340,2,3,36,0,3,23,38],["sour cream",198,2.4,4.6,19,0,3,12,40],["cream",340,2,3,36,0,3,23,38],["coconut milk",230,2.3,6,24,2,3,21,15],["whole milk",61,3.2,4.8,3.3,0,5,1.9,43],["milk",60,3.2,5,3.3,0,5,1.9,44],["yogurt",61,3.5,4.7,3.3,0,4.7,2,46],["cheese",402,25,1.3,33,0,0.5,21,621],
 ["onion",40,1.1,9,0.1,1.7,4.2,0,4],["garlic",149,6,33,0.5,2.1,1,0.1,17],["ginger",80,1.8,18,0.8,2,1.7,0.2,13],["tomato paste",82,4.3,19,0.5,2.9,12,0.1,59],["crushed tomatoes",32,1.6,7,0.3,1.9,4,0,130],["tomato",18,0.9,3.9,0.2,1.2,2.6,0,5],["carrot",41,0.9,10,0.2,2.8,4.7,0,69],["bell pepper",26,1,6,0.3,2.1,4.2,0.1,4],["peppers & onions",35,1,7,0.2,2,4,0,5],["pepper",26,1,6,0.3,2.1,4.2,0,4],["zucchini",17,1.2,3.1,0.3,1,2.5,0.1,8],["spinach",23,2.9,3.6,0.4,2.2,0.4,0.1,79],["mushroom",22,3.1,3.3,0.3,1,2,0,5],["broccoli",34,2.8,7,0.4,2.6,1.7,0,33],["cilantro",23,2,4,0.5,2.8,0.9,0,46],["parsley",36,3,6,0.8,3.3,0.9,0.1,56],["potato",77,2,17,0.1,2.2,0.8,0,6],
 ["sugar",387,0,100,0,0,100,0,1],["brown sugar",380,0,98,0,0,97,0,28],["powdered sugar",389,0,100,0,0,100,0,2],["honey",304,0.3,82,0,0.2,82,0,4],["maple syrup",260,0,67,0,0,60,0,12],
 ["soy sauce",53,8,5,0.6,0.8,0.4,0,5493],["oyster sauce",51,2,11,0.3,0.3,9,0,2733],["fish sauce",35,5,4,0,0,4,0,7851],["sriracha",93,2,19,1,1,15,0,2124],["ketchup",101,1,27,0.1,0.3,22,0,907],["mayonnaise",680,1,0.6,75,0,0.6,11,635],["mayo",680,1,0.6,75,0,0.6,11,635],["vinegar",18,0,0.9,0,0,0.4,0,5],["lemon juice",22,0.4,6.9,0.2,0.3,2.5,0,1],["lime juice",25,0.4,8.4,0.1,0.4,1.7,0,1],
 ["japanese curry",470,6,45,29,3,12,14,2000],["curry paste",150,3,10,11,3,6,9,1500],["curry powder",325,14,56,14,33,3,2,52],["coconut",354,3.3,15,33,9,6,30,20],
 ["peanut butter",588,25,20,50,6,9,10,152],["almond flour",571,21,20,50,11,4,3.8,1],["cashews",553,18,30,44,3.3,6,8,12],["cashew",553,18,30,44,3.3,6,8,12],["flaxseed",534,18,29,42,27,1.5,3.7,30],
 ["baking soda",0,0,0,0,0,0,0,27360],["baking powder",53,0,28,0,0.2,0,0,10600],["salt",0,0,0,0,0,0,0,38758],["water",0,0,0,0,0,0,0,0],["msg",0,0,0,0,0,0,0,12000],["vanilla",288,0.1,13,0.1,0,13,0,9],
 ["cocoa",228,20,58,14,37,1.8,8,21],
 ["garam masala",350,13,50,13,25,3,2,60],["kasuri methi",323,23,58,6,25,0,1,67],["methi",323,23,58,6,25,0,1,67],["fenugreek",323,23,58,6,25,0,1,67],
 ["kashmiri chili",300,12,55,15,35,10,2,35],["red chili",300,12,55,15,35,10,2,35],["chilli",300,12,55,15,35,10,2,35],["chili powder",282,13,50,14,35,7,2,900],["cayenne",318,12,57,17,27,10,3,30],
 ["ground cumin",375,18,44,22,11,2,1.5,168],["cumin",375,18,44,22,11,2,1.5,168],["ground coriander",298,12,55,18,42,0,1,35],["coriander",298,12,55,18,42,0,1,35],
 ["turmeric",312,10,67,3,22,3,1,27],["paprika",282,14,54,13,35,10,2,68],["cinnamon",247,4,81,1.2,53,2,0.3,10],["cardamom",311,11,68,7,28,0,1,18],
 ["cloves",274,6,66,13,34,2,4,277],["clove",274,6,66,13,34,2,4,277],["mustard seed",508,26,28,36,12,7,2,13],["mustard",508,26,28,36,12,7,2,13],["fennel",345,16,52,15,40,0,1,88],
 ["black pepper",251,10,64,3,25,0,1,20],["nutmeg",525,6,49,36,21,28,25,16],["bay leaf",313,8,75,8,26,0,2,23],["asafoetida",297,4,68,1,4,0,0,50],["hing",297,4,68,1,4,0,0,50],["curry leaves",108,6,19,1,6,0,0,50],["ground ginger",335,9,72,4,14,3,2,27]
];
function nutrFor(name){ const n=norm(name);
  const L=LOOKUP[n]; if(L && L.per100g && L.per100g.kcal!=null){ const p=L.per100g; return {kcal:p.kcal,p:p.p||0,c:p.c||0,f:p.f||0,fiber:p.fiber||0,sugar:p.sugar||0,satfat:p.satfat||0,sodium:p.sodium||0}; }
  let best=null,len=-1; for(const row of NUTR){ if(n.includes(row[0])&&row[0].length>len){best=row;len=row[0].length;} } return best?{kcal:best[1],p:best[2],c:best[3],f:best[4],fiber:best[5],sugar:best[6],satfat:best[7],sodium:best[8]}:null; }
/* per-item grams for common countable ingredients */
const PERCOUNT=[["chicken breast",170],["chicken thigh",90],["egg",50],["onion",110],["garlic clove",5],["clove",5],["garlic",5],["tomato",120],["potato",170],["carrot",60],["lemon",100],["lime",67],["banana",118],["apple",180],["bell pepper",120],["pepper",120],["jalapeno",15],["chili",15],["green onion",15],["scallion",15],["mushroom",18],["zucchini",200],["cucumber",300],["avocado",150],["slice",30],["shallot",40],["celery stalk",40],["celery",40],["sweet potato",130],["red onion",110],["orange",130],["cherry tomato",17],["egg white",33],["egg yolk",17],["bacon",15],["sausage",40],["tortilla",30],["corn",100],["leek",90],["eggplant",250],["radish",5],["drumstick",90],["chicken wing",30],["strawberry",12],["date",8],["olive",4],["serrano",6],["thai chili",5],["kiwi",75],["pear",180],["peach",150],["plum",65],["fig",50]];
function perCount(name){ const n=norm(name); let best=null,len=-1; for(const row of PERCOUNT){ if(n.includes(row[0])&&row[0].length>len){best=row[1];len=row[0].length;} } return best; }
function gramsOf(name,amount){
  const p=parseAmt(amount); if(!p||p.n==null) return null;
  const A=toBase(p.n, p.unit||"");
  if(A.dim==="w") return A.v;
  if(A.dim==="v"){ const inv=invByName(name); let d=inv?itemDensity(inv):null; if(d==null) d=autoDensity(name); if(d==null) d=1; return A.v*d; }
  let pc=perCount(name); if(pc==null){ const L=LOOKUP[norm(name)]; if(L && L.percount!=null) pc=L.percount; } if(pc!=null) return p.n*pc;
  const u=A.dim.slice(2); const CONT={can:400,jar:340,package:400,bag:400,box:400,bunch:80}; if(CONT[u]!=null) return p.n*CONT[u];
  return null;
}
function recipeNutrition(r){
  const serv=Math.max(1, num(r.servings)||1);
  const lm=r.lastMade||null;
  let kcal=0,pr=0,cb=0,ft=0,fb=0,sg=0,sf=0,so=0,counted=0,total=0; const skipped=[];
  allReqs(r).forEach(q=>{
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
const ALWAYS_OK=new Set(["water","tap water","cold water","warm water","hot water","ice","ice water"]);
function partOK(p){
  if(!p.name||!p.name.trim()) return true;
  if(ALWAYS_OK.has(norm(p.name))) return true;
  const inv=invByName(p.name); if(!inv) return false;
  const have=num(inv.qty); if(have<=0) return false;
  const pa=parseAmt(p.amount);
  if(!pa || pa.n==null) return true;
  const ru=(pa.unit&&pa.unit.trim())?pa.unit:inv.unit;
  const need=convertFor(pa.n, ru, inv.unit, inv);
  if(need==null) return true;
  return have >= need - 1e-9;
}
/* If a part is present but short, returns what's on hand; else null */
function altShort(p){ const inv=invByName(p.name); if(!inv||num(inv.qty)<=0) return null; return partOK(p)?null:{have:num(inv.qty),unit:inv.unit}; }
/* sections -> items (requirements) -> alts (OR) -> parts (AND).
   A requirement is satisfied if ANY alt is satisfied; an alt needs ALL its parts in stock. */
function altSat(alt){ const ps=(alt.parts||[]).filter(p=>p.name&&p.name.trim()); return ps.length>0 && ps.every(partOK); }
function allReqs(r){ const out=[]; (r.sections||[]).forEach(sec=>(sec.items||[]).forEach(it=>{ const alts=(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim())})).filter(a=>a.parts.length); if(alts.length) out.push({alts,section:sec.title||"",optional:!!it.optional}); })); return out; }
function allAltNames(r){ const s=new Set(); allReqs(r).forEach(q=>q.alts.forEach(a=>a.parts.forEach(p=>s.add(p.name)))); return [...s]; }
function reqLabel(q){ return q.alts.map(a=>a.parts.map(p=>p.name).join(" + ")).join(" or "); }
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
  const missing=keys.filter(k=>groups[k].some(q=>{ const alt=q.alts.find(a=>altSat(a)); if(!alt) return true;
    return alt.parts.some(p=>{ const inv=invByName(p.name); return inv && over.has(inv.id); }); }));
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
function ctl(id,opts,cur){ return `<select class="filter chevsel" id="${id}">${opts.map(o=>`<option value="${esc(o[0])}" ${(o[0]+"")===(cur+"")?"selected":""}>${esc(o[1])}</option>`).join("")}</select>`; }
function bindFilter(id,key,tab){ const el=$("#"+id); if(el) el.onchange=e=>{ FILT[tab][key]=e.target.value; render(); }; }
function bindSort(id,tab){ const el=$("#"+id); if(el) el.onchange=e=>{ FILT[tab].sort=e.target.value; FILT[tab].dir=1; render(); }; }
function flipDir(tab){ FILT[tab].dir*=-1; render(); }
function dirBtn(tab){ const d=FILT[tab].dir<0; return `<button class="dirbtn" title="${d?'Descending':'Ascending'} \u2014 tap to flip" onclick="flipDir('${tab}')">${d?'\u2193':'\u2191'}</button>`; }

function initChrome(){
  $("#nav").innerHTML=NAV.map(([t,l,c])=>`<button data-tab="${t}" class="${t===TAB?'active':''}" style="--tab:${c}"><span class="navico">${ICONS[t]}</span><span>${l}</span></button>`).join("");
  $("#nav").querySelectorAll("button").forEach(b=>b.onclick=()=>{ TAB=b.dataset.tab; render(); window.scrollTo(0,0); });
  $("#fab").innerHTML=ICONS.plus;
  $("#brandIcon").innerHTML=ICONS.prepped;
  $("#menuBtn").innerHTML=ICONS.menu;
}
function render(){
  $("#nav").querySelectorAll("button").forEach(b=>b.classList.toggle("active",b.dataset.tab===TAB));
  $("#fab").style.display = (TAB==="prepped"||TAB==="inventory"||TAB==="recipes") ? "grid":"none";
  ({prepped:renderPrepped, inventory:renderInventory, recipes:renderRecipes, restock:renderRestock}[TAB])($("#view"));
  enhanceSelects($("#view"));
}
function empty(iconName,title,sub){ return `<div class="empty"><div class="big">${ICONS[iconName]}</div><div style="font-weight:700;color:var(--ink)">${title}</div><div>${sub}</div></div>`; }
function clearSearch(kind){ search[kind]=""; render(); }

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
  let h=`<div class="viewhead"><h2>Prepped Food</h2><span class="count">${items.length} in stock</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="prepSearch" placeholder="Search meals&hellip;" value="${esc(search.prepped)}">${search.prepped?`<button class="clearx" title="clear" onclick="clearSearch('prepped')">${ICONS.x}</button>`:""}</div>`
    +ctl("prepCat",[["All","All categories"],...REC_CATS.map(c=>[c,c])],F.cat)
    +ctl("prepLoc",[["All","All locations"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("prepSort",[["fresh","Sort: Freshness"],["amount","Sort: Amount"],["name","Sort: Name"],["category","Sort: Category"],["location","Sort: Location"]],F.sort)+dirBtn("prep")+`</div>`;

  if(!items.length) h+=empty("prepped","No prepped meals yet","Tap + to add a batch you've cooked.");
  items.forEach(p=>{
    const st=levelStatus(p), fr=freshness(p.bestBy), dd=daysUntil(p.bestBy);
    h+=`<div class="card">
      <div class="row1"><div class="nm">${esc(p.name)}</div>
        <div class="stepper"><button onclick="bumpPrep('${p.id}',-1)">&minus;</button><div class="val">${fmtQty(p.servings)}</div><button onclick="bumpPrep('${p.id}',1)">+</button></div></div>
      <div class="sub"><span>${esc(p.location||"")}</span>${p.category?`<span>${esc(p.category)}</span>`:""}${p.dateMade?`<span>made ${fmtDate(p.dateMade)}</span>`:""}${dd!==null?`<span>best by ${fmtDate(p.bestBy)} (${dd}d)</span>`:""}</div>
      <div class="chips"><span class="chip ${st.c}">${st.t==='OUT'?'OUT':st.t==='LOW'?'LOW &middot; '+fmtQty(p.servings)+' left':fmtQty(p.servings)+' servings'}</span>${fr?`<span class="chip ${fr.c}">${fr.t}</span>`:""}</div>
      ${p.notes?`<div class="notes">${esc(p.notes)}</div>`:""}
      <div class="cardactions"><button class="linkbtn" onclick="editPrep('${p.id}')">Edit</button><button class="linkbtn" onclick="del('prepped','${p.id}')">Delete</button></div>
    </div>`;
  });
  v.innerHTML=h;
  const ps=$("#prepSearch"); if(ps) ps.oninput=e=>{search.prepped=e.target.value; const pos=e.target.selectionStart; renderPrepped(v); const s2=$("#prepSearch"); s2.focus(); s2.setSelectionRange(pos,pos);};
  bindFilter("prepCat","cat","prep"); bindFilter("prepLoc","loc","prep"); bindSort("prepSort","prep");
}
function bumpPrep(id,d){
  const p=DB.prepped.find(x=>x.id===id); if(!p) return;
  p.servings=Math.max(0,num(p.servings)+d);
  save(); render();
  if(p.servings===0 && d<0){
    confirmDialog("\u201c"+(p.name||"This meal")+"\u201d is all gone \u2014 remove it from Prepped?","Remove",function(){ DB.prepped=DB.prepped.filter(x=>x.id!==id); save(); render(); toast("Removed"); });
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
  let h=`<div class="viewhead"><h2>Inventory</h2><span class="count">${items.length} items</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="invSearch" placeholder="Search ingredients&hellip;" value="${esc(search.inventory)}">${search.inventory?`<button class="clearx" title="clear" onclick="clearSearch('inventory')">${ICONS.x}</button>`:""}</div>`
    +ctl("invCat",[["All","All categories"],...INV_CATS.map(c=>[c,c])],F.cat)
    +ctl("invLoc",[["All","All locations"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("invSort",[["name","Sort: Name"],["cat","Sort: Category"],["loc","Sort: Location"],["exp","Sort: Expiry"],["qty","Sort: Amount"]],F.sort)+dirBtn("inv")+`</div>`;

  if(!items.length) h+=empty("inventory","Nothing here","Adjust filters, or tap + to add an item.");
  items.forEach(i=>{
    const st=levelStatus(i), fr=freshness(i.bestBy);
    h+=`<div class="card" style="background:${tint(i.category)}">
      <div class="row1"><div class="nm">${esc(i.name)}</div>
        <div class="qwrap"><div class="qval">${fmtQty(i.qty)}</div><span class="q">${esc(i.unit||"")}</span></div></div>
      <div class="sub"><span>${esc(i.category||"")}</span><span>${esc(i.location||"")}</span>${i.dateIn?`<span>bought ${fmtDate(i.dateIn)}</span>`:""}${i.bestBy?`<span>best by ${fmtDate(i.bestBy)}</span>`:""}</div>
      <div class="chips"><span class="chip ${st.c}">${st.t}</span>${fr?`<span class="chip ${fr.c}">${fr.t}</span>`:""}</div>
      ${i.notes?`<div class="notes">${esc(i.notes)}</div>`:""}
      <div class="cardactions"><button class="linkbtn" onclick="usedUp('${i.id}')">Used it all</button><button class="linkbtn" onclick="editInv('${i.id}')">Edit</button><button class="linkbtn" onclick="del('inventory','${i.id}')">Delete</button></div>
    </div>`;
  });
  v.innerHTML=h;
  $("#invSearch").oninput=e=>{search.inventory=e.target.value; const p=e.target.selectionStart; renderInventory(v); const s=$("#invSearch"); s.focus(); s.setSelectionRange(p,p);};
  bindFilter("invCat","cat","inv"); bindFilter("invLoc","loc","inv"); bindSort("invSort","inv");
}
function usedUp(id){ const i=DB.inventory.find(x=>x.id===id); if(!i)return; i.qty=0; save(); render(); toast("Marked out \u2014 it's on your Restock list"); }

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
  let h=`<div class="viewhead"><h2>Recipes</h2><span class="count">${canNow} you can make now</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="recSearch" placeholder="Search recipes&hellip;" value="${esc(search.recipes)}">${search.recipes?`<button class="clearx" title="clear" onclick="clearSearch('recipes')">${ICONS.x}</button>`:""}</div>`
    +ctl("recCat",[["All","All categories"],...REC_CATS.map(c=>[c,c])],F.cat)
    +ctl("recMake",[["All","All recipes"],["ready","Can make now"],["almost","Almost"]],F.make)
    +ctl("recSort",[["make","Sort: Best match"],["az","Sort: Name"],["cat","Sort: Category"]],F.sort)+dirBtn("rec")+`</div>`;
  if(!list.length) h+=empty("recipes","No recipes yet","Tap + to add one.");
  let lastHdr=null;
  list.forEach(({r,s})=>{
    let hdr=null;
    if(F.sort==="make") hdr=RANK_LABEL[makeRank(s)];
    else if(F.sort==="cat") hdr=r.category||"Uncategorized";
    if(hdr!==null && hdr!==lastHdr){ h+=`<div class="group-h">${esc(hdr)}</div>`; lastHdr=hdr; }
    const cls=s.need===0?"mk-no":s.makeable?"mk-yes":s.missing.length<=2?"mk-close":"mk-no";
    const badge=s.makeable?`<span class="badge-ok">${ICONS.check}</span>`:s.need?`<span class="chip low">${s.have}/${s.need}</span>`:"";
    const line=s.need===0
      ? `<div class="missing" style="color:var(--muted)">No ingredients added yet</div>`
      : s.missing.length
        ? `<div class="missing">Missing: <b>${s.missing.map(esc).join(", ")}</b></div>`
        : `<div class="missing" style="color:var(--ok-ink)">You have everything</div>`;
    h+=`<div class="card ${cls}" onclick="openRecipe('${r.id}')">
      <div class="row1"><div class="nm">${esc(r.name)}</div>${badge}</div>
      <div class="sub">${r.category?`<span>${esc(r.category)}</span>`:""}${r.servings?`<span>serves ${esc(r.servings)}</span>`:""}<span>${recipeIngredientCount(r)} ingredients</span>${missingAmounts(r)?`<span class="needsamt">needs amounts</span>`:""}</div>
      ${line}
    </div>`;
  });
  v.innerHTML=h;
  $("#recSearch").oninput=e=>{search.recipes=e.target.value; const p=e.target.selectionStart; renderRecipes(v); const s=$("#recSearch"); s.focus(); s.setSelectionRange(p,p);};
  bindFilter("recCat","cat","rec"); bindFilter("recMake","make","rec"); bindSort("recSort","rec");
}
function nutPanelHTML(r){
  const nut=recipeNutrition(r); if(!nut) return "";
  return `<div class="group-h">Nutrition &middot; per serving (estimated)</div>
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
    </div>${nut.basedOnMade?`<div class="nuthint">based on the version you last made</div>`:""}${nut.skipped&&nut.skipped.length?`<div class="nuthint">rough estimate &mdash; no nutrition data for: ${[...new Set(nut.skipped)].map(esc).join(", ")}</div>`:""}`;
}
function openRecipe(id, servOverride){
  const r=DB.recipes.find(x=>x.id===id); if(!r)return; openRecipeId=id; allAltNames(r).forEach(requestLookup); const s=recipeStatus(r);
  const base=num(r.servings), cur=servOverride!=null?Math.max(1,num(servOverride)):base, factor=base>0?cur/base:1;
  let h=`<h3>${esc(r.name)}</h3>
    <div class="sub" style="margin:-6px 0 12px">${r.category?`<span>${esc(r.category)}</span> &middot; `:""}${base>0?`serves ${fmtQty(base)}`:""}</div>
    <div class="chips">${s.makeable?`<span class="badge-ok">${ICONS.check}</span><span class="chip ok">You can make this</span>`:s.need?`<span class="chip low">Have ${s.have} of ${s.need} &mdash; missing ${s.missing.length}</span>`:`<span class="chip">No ingredients listed</span>`}</div>`;
  if(base>0) h+=`<div class="servscale">Scale to <div class="stepper"><button onclick="openRecipe('${r.id}',${cur-1})">&minus;</button><div class="val">${fmtQty(cur)}</div><button onclick="openRecipe('${r.id}',${cur+1})">+</button></div> servings${cur!==base?` <button class="linkbtn" onclick="openRecipe('${r.id}')">reset</button>`:""}</div>`;
  (r.sections||[]).forEach(sec=>{
    const items=(sec.items||[]).map(it=>({optional:!!it.optional, alts:(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim())})).filter(a=>a.parts.length)})).filter(it=>it.alts.length);
    if(!items.length) return;
    h+=`<div class="group-h">${sec.title?esc(sec.title):"Ingredients"}</div>`;
    items.forEach(q=>{
      const opt=q.optional; const have=reqHave(q);
      const altsHtml=q.alts.map(alt=>alt.parts.map(p=>{const amt=showAmount(p,factor); const sh=altShort(p); const noamt=!(p.amount&&p.amount.trim()); return `<span class="alt ${partOK(p)?'alt-have':''}">${esc(p.name)}${p.prep?`<span class="prepnote">, ${esc(p.prep)}</span>`:""}${amt?` <span class="amt2">${esc(amt)}</span>`:""}${noamt?` <span class="noamt">add amount</span>`:""}${sh?` <span class="short">have ${fmtQty(sh.have)} ${esc(sh.unit||"")}</span>`:""}${p.note?` <span class="ingnote">\u2014 ${esc(p.note)}</span>`:""}</span>`;}).join(`<span class="orsep">+</span>`)).join(`<span class="orsep">or</span>`);
      const mk=opt?(have?`<span class="mark have">${ICONS.check}</span>`:`<span class="mark opt">&ndash;</span>`):`<span class="mark ${have?'have':'no'}">${have?ICONS.check:ICONS.x}</span>`;
      h+=`<div class="rd-ing">${mk}<span class="reqtext">${altsHtml}${opt?` <span class="optnote">optional</span>`:""}</span></div>`;
    });
  });
  h+=`<div id="nutWrap">${nutPanelHTML(r)}</div>`;
  if(r.instructions){ h+=`<div class="group-h">Instructions</div><div class="rd-steps">${parseTimers(esc(r.instructions))}</div>`; }
  if(r.notes){ h+=`<div class="group-h">Notes</div><div class="rd-steps">${esc(r.notes)}</div>`; }
  if(r.source){ const u=r.source.trim(); const isUrl=/^(https?:\/\/|www\.)/i.test(u)||/^[^\s]+\.[a-z]{2,}(\/|$)/i.test(u);
    const href=isUrl?(/^https?:/i.test(u)?u:"https://"+u):null;
    h+=`<div class="group-h">Source</div><div class="rd-steps">${href?`<a class="srclink" href="${esc(href)}" target="_blank" rel="noopener">${esc(u)}</a>`:esc(u)}</div>`; }
  h+=`<div class="btnrow">
        <button class="btn primary" onclick="openCook('${r.id}')">I made this</button>
        <button class="btn ghost" onclick="editRecipe('${r.id}')">Edit</button>
      </div>
      <div class="btnrow"><button class="btn ghost" style="flex:1" onclick="openShoppingList('${r.id}')">Shopping list</button></div>
      <div class="btnrow"><button class="btn danger" style="flex:1" onclick="del('recipes','${r.id}')">Delete recipe</button></div>`;
  openSheet(h);
}
/* ---- Cook flow: auto-deplete inventory + optionally log to prepped ---- */
let cookDraft=null;
function openCook(id){
  const r=DB.recipes.find(x=>x.id===id); if(!r) return;
  const rows=[], untracked=[];
  allReqs(r).forEach(q=>{
    const alts=q.alts.map(alt=>({
      label: alt.parts.map(p=>p.name).join(" + "),
      parts: alt.parts.filter(p=>!ALWAYS_OK.has(norm(p.name))).map(p=>{ const inv=invByName(p.name); return inv?{name:p.name,invId:inv.id,unit:inv.unit,have:num(inv.qty),raw:p.amount,use:deductGuess(p.amount,inv)}:null; }).filter(Boolean)
    }));
    if(!alts.some(a=>a.parts.length)){ if(!q.optional && !q.alts.every(a=>a.parts.every(p=>ALWAYS_OK.has(norm(p.name))))) untracked.push(reqLabel(q)); return; }
    let chosen=q.alts.findIndex(a=>altSat(a)); if(chosen<0) chosen=alts.findIndex(a=>a.parts.length); if(chosen<0) chosen=0;
    if(!alts[chosen].parts.length){ const c2=alts.findIndex(a=>a.parts.length); if(c2>=0) chosen=c2; }
    rows.push({key:reqLabel(q), optional:!!q.optional, used:!q.optional, alts, chosen});
  });
  cookDraft={id:r.id, category:r.category||"", rows, untracked, addPrep:true, servings:r.servings||4, location:"Freezer", name:r.name};
  allAltNames(r).forEach(requestLookup);
  renderCook();
}
let cookOpen=false;
function renderCook(){
  cookOpen=true; const d=cookDraft;
  let h=`<h3>I made ${esc(d.name)}</h3>`;
  if(d.rows.length){
    h+=`<div class="group-h">Use from inventory</div>`;
    d.rows.forEach((row,i)=>{
      const alt=row.alts[row.chosen];
      const picker = row.alts.length>1
        ? `<select class="ckpick chevsel" onchange="cookPick(${i},this.value)">${row.alts.map((a,ai)=>`<option value="${ai}" ${ai===row.chosen?"selected":""}>${esc(a.label)}</option>`).join("")}</select>`
        : `<div class="ck-nm">${esc(alt.label)}</div>`;
      const head = row.optional
        ? `<div class="ckopt"><input type="checkbox" ${row.used?"checked":""} onchange="cookUse(${i},this.checked)">${picker}<span class="optnote">optional</span></div>`
        : picker;
      h+=`<div class="cookgroup${row.optional&&!row.used?' off':''}">${head}`;
      if(alt.parts.length) alt.parts.forEach((p,pi)=>{
        h+=`<div class="cookrow"><div style="flex:1"><div class="ck-sub2">${esc(p.name)} &middot; have ${fmtQty(p.have)} ${esc(p.unit||"")}</div></div>
          <div class="stepper"><button onclick="cookAdj(${i},${pi},-1)">&minus;</button><input class="ck-in" id="ck_${i}_${pi}" type="number" step="any" value="${fmtQty(p.use)}" oninput="cookSet(${i},${pi},this.value)"><button onclick="cookAdj(${i},${pi},1)">+</button></div>
          <span class="ck-u">${esc(p.unit||"")}</span></div>`;
      });
      else h+=`<div class="ck-sub2" style="padding:2px 0;color:var(--muted)">nothing tracked to deduct</div>`;
      h+=`</div>`;
    });
  }
  if(d.untracked.length){
    h+=`<div class="hint" style="margin-top:12px">Not in inventory: ${d.untracked.map(esc).join(", ")}</div>`;
  }
  h+=`<div class="group-h">Add to prepped meals</div>
    <label class="ckline"><input type="checkbox" id="ck_add" ${d.addPrep?"checked":""} onchange="cookDraft.addPrep=this.checked"> Log <b>${esc(d.name)}</b> as a prepped meal</label>
    <div class="grid2" style="margin-top:10px">${F("Servings made","ck_serv",d.servings,"number")}${Fsel("Location","ck_loc",LOCATIONS,d.location)}</div>
    <div class="btnrow"><button class="btn ghost" onclick="closeSheet()">Cancel</button><button class="btn primary" onclick="cookApply()">Done</button></div>`;
  openSheet(h, ()=>cookApply());
}
function cookPick(i,ai){ cookDraft.rows[i].chosen=num(ai); renderCook(); }
function cookUse(i,checked){ cookDraft.rows[i].used=checked; renderCook(); }
function cookSet(i,pi,v){ const p=cookDraft.rows[i].alts[cookDraft.rows[i].chosen].parts[pi]; p.use=Math.max(0,num(v)); p.edited=true; }
function cookAdj(i,pi,dl){ const p=cookDraft.rows[i].alts[cookDraft.rows[i].chosen].parts[pi]; p.use=Math.max(0,+(num(p.use)+dl).toFixed(2)); p.edited=true; const el=document.getElementById("ck_"+i+"_"+pi); if(el) el.value=fmtQty(p.use); }
function cookApply(){
  const d=cookDraft;
  const addPrep=document.getElementById("ck_add").checked;
  const serv=num(val("ck_serv"))||d.servings;
  const loc=val("ck_loc");
  d.rows.forEach(row=>{ if(!row.used) return; row.alts[row.chosen].parts.forEach(p=>{ if(num(p.use)>0){ const inv=DB.inventory.find(z=>z.id===p.invId); if(inv) inv.qty=Math.max(0,+(num(inv.qty)-num(p.use)).toFixed(2)); } }); });
  const lm={}; d.rows.forEach(row=>{ lm[row.key]={alt:row.chosen, used:!!row.used}; }); const rec=DB.recipes.find(x=>x.id===d.id); if(rec) rec.lastMade=lm;
  if(addPrep) DB.prepped.push({id:uid(), name:d.name, category:d.category||"", servings:serv, startServings:serv, location:loc, dateMade:today(), bestBy:"", notes:""});
  save(); closeSheet(); TAB = addPrep ? "prepped" : "inventory"; toast("Cooked \u2014 inventory updated"); render();
}

/* ---------- RESTOCK ---------- */
function renderRestock(v){
  const F=FILT.restock, rq=norm(search.restock);
  let low=DB.inventory.filter(i=>levelStatus(i).t!=="OK");
  if(rq) low=low.filter(i=>norm(i.name).includes(rq));
  if(F.loc!=="All") low=low.filter(i=>i.location===F.loc);
  if(F.status!=="All") low=low.filter(i=>levelStatus(i).t===F.status);
  const rank=i=>levelStatus(i).t==="OUT"?0:1;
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
    const parts=q.alts.flatMap(a=>a.parts).filter(p=>p.name&&p.name.trim());
    if(parts.length && !parts.some(p=>stockedNames.has(norm(p.name))||ALWAYS_OK.has(norm(p.name)))) untracked.add(reqLabel(q)); }));
  const unt=[...untracked].filter(n=>!rq||norm(n).includes(rq)).sort();
  const showUnt = F.loc==="All" && F.status!=="LOW" && unt.length>0;
  let h=`<div class="viewhead"><h2>Restock List</h2><span class="count">${low.length} item${low.length===1?"":"s"}</span></div>`;
  h+=`<div class="tools"><div class="search">${ICONS.search}<input id="rstSearch" placeholder="Search restock&hellip;" value="${esc(search.restock)}">${search.restock?`<button class="clearx" title="clear" onclick="clearSearch('restock')">${ICONS.x}</button>`:""}</div>`
    +ctl("rstLoc",[["All","All locations"],...LOCATIONS.map(l=>[l,l])],F.loc)
    +ctl("rstStatus",[["All","Any status"],["OUT","Out"],["LOW","Low"]],F.status)
    +ctl("rstSort",[["status","Sort: Status"],["name","Sort: Name"],["location","Sort: Location"],["amount","Sort: Amount left"]],F.sort)
    +dirBtn("restock")+`</div>`;
  if(!low.length && !showUnt) h+=empty("restock","All stocked up","Nothing is low or out. Nice.");
  low.forEach(i=>{ const st=levelStatus(i);
    h+=`<div class="card" style="padding:12px 14px;background:${tint(i.category)}"><div class="row1"><div class="nm" style="font-size:16px">${esc(i.name)}</div><span class="chip ${st.c}">${st.t}</span></div>
      <div class="sub"><span>have ${fmtQty(i.qty)} ${esc(i.unit||"")}</span>${i.category?`<span>${esc(i.category)}</span>`:""}${i.location?`<span>${esc(i.location)}</span>`:""}</div></div>`; });
  if(showUnt){
    h+=`<div class="group-h">Not in inventory (needed by recipes)</div>`;
    unt.forEach(n=>{ h+=`<div class="card" style="padding:12px 14px;background:${tint(n)}"><div class="row1"><div class="nm" style="font-size:16px">${esc(n)}</div><span class="chip out">MISSING</span></div></div>`; });
  }
  h+=`<div class="btnrow"><button class="btn ghost" onclick="copyRestock()">Copy list</button></div>`;
  v.innerHTML=h;
  const rs=$("#rstSearch"); if(rs) rs.oninput=e=>{search.restock=e.target.value; const pos=e.target.selectionStart; renderRestock(v); const s2=$("#rstSearch"); s2.focus(); s2.setSelectionRange(pos,pos);};
  bindFilter("rstLoc","loc","restock"); bindFilter("rstStatus","status","restock"); bindSort("rstSort","restock");
}
function copyRestock(){
  const low=DB.inventory.filter(i=>levelStatus(i).t!=="OK");
  const txt=low.map(i=>"- "+i.name+" ("+levelStatus(i).t+")").join("\n");
  if(navigator.clipboard) navigator.clipboard.writeText(txt).then(()=>toast("Copied to clipboard")).catch(()=>toast("Couldn't copy"));
  else toast("Clipboard not available");
}
function shopLists(id){ const r=DB.recipes.find(x=>x.id===id); const s=recipeStatus(r); const optMissing=allReqs(r).filter(q=>q.optional&&!reqHave(q)).map(reqLabel); return {r,s,optMissing}; }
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
  if(navigator.clipboard) navigator.clipboard.writeText(txt).then(()=>toast("Copied to clipboard")).catch(()=>toast("Couldn't copy"));
  else toast("Clipboard not available");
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

    ${saveRow(()=>savePrep(id))}`, ()=>savePrep(id));
}
function savePrep(id){
  const o={name:val("p_name").trim(),category:val("p_cat"),servings:num(val("p_serv")),location:val("p_loc"),
    dateMade:val("p_made"),bestBy:val("p_best"),notes:val("p_notes").trim()};
  if(!o.name) return toast("Name required");
  if(id){ const t=DB.prepped.find(x=>x.id===id); Object.assign(t,o);
    if(o.servings>num(t.startServings)) t.startServings=o.servings; if(t.startServings===undefined) t.startServings=o.servings; delete t.alertAt; }
  else { o.id=uid(); o.startServings=o.servings; DB.prepped.push(o); }
  save(); closeSheet(); render(); toast("Saved");
}
function editInv(id,pre){
  const i = id?DB.inventory.find(x=>x.id===id):Object.assign({name:"",category:"",qty:1,unit:"",location:"Fridge",dateIn:"",bestBy:"",notes:""},pre||{});
  const nameField=`<div class="field"><label>Ingredient</label><input id="i_name" type="text" value="${esc(i.name)}" oninput="onIngName(this.value)"></div>`;
  const catField=`<div class="field"><label>Category ${id?"":"(auto)"}</label><select class="chevsel" id="i_cat" onchange="this.dataset.userset=1">${INV_CATS.map(o=>`<option ${o===i.category?"selected":""}>${esc(o)}</option>`).join("")}</select></div>`;
  const locField=`<div class="field"><label>Location ${id?"":"(auto)"}</label><select class="chevsel" id="i_loc" onchange="this.dataset.userset=1">${LOCATIONS.map(o=>`<option ${o===i.location?"selected":""}>${esc(o)}</option>`).join("")}</select></div>`;
  const c=i.conv||{};
  const uopt=(id2,cur)=>`<select class="chevsel" id="${id2}">${UNITS.map(u=>`<option value="${esc(u)}"${normUnit(u)===normUnit(cur||"")&&(u!==""||!cur)?" selected":""}>${u===""?"unit":esc(u)}</option>`).join("")}</select>`;
  const convField=`<div class="field"><label>Conversion (optional)</label>
    <div class="convrow">
      <input id="c_an" type="number" step="any" placeholder="1" value="${c.an!=null?esc(c.an):""}">
      ${uopt("c_au",c.au||"cup")}
      <span class="conveq">=</span>
      <input id="c_bn" type="number" step="any" placeholder="205" value="${c.bn!=null?esc(c.bn):""}">
      ${uopt("c_bu",c.bu||"g")}
    </div>
    <div class="subhint" id="c_hint"></div></div>`;
  openSheet(`<h3>${id?"Edit":"Add"} inventory item</h3>
    ${nameField}
    <div class="grid2">${F("Amount","i_qty",i.qty,"number")}${Fsel("Unit","i_unit",UNITS,i.unit)}</div>
    <div class="grid2">${catField}${locField}</div>
    <div class="grid2">${Fdate("Date bought","i_in",i.dateIn)}${Fdate("Best by","i_best",i.bestBy)}</div>
    ${convField}
    ${Ftext("Notes","i_notes",i.notes)}

    ${saveRow(()=>saveInv(id))}`, ()=>saveInv(id));
  if(id){ ["i_cat","i_loc"].forEach(x=>{const s=document.getElementById(x); if(s)s.dataset.userset=1;}); }  // don't auto-change an existing item
  else onIngName(i.name);
  updateConvHint();
}
function saveInv(id){
  const o={name:val("i_name").trim(),category:val("i_cat"),qty:num(val("i_qty")),unit:val("i_unit"),
    location:val("i_loc"),dateIn:val("i_in"),bestBy:val("i_best"),notes:val("i_notes").trim()};
  if(!o.name) return toast("Name required");
  const an=num(val("c_an")), bn=num(val("c_bn")), au=val("c_au"), bu=val("c_bu");
  const conv=(an>0&&bn>0&&au&&bu)?{an,au,bn,bu}:null;
  if(conv) o.conv=conv;
  if(id){ const t=DB.inventory.find(x=>x.id===id); Object.assign(t,o);
    if(!conv) delete t.conv;
    if(o.qty>num(t.startQty)) t.startQty=o.qty; if(t.startQty===undefined) t.startQty=o.qty; delete t.alertAt; }
  else { o.id=uid(); o.startQty=o.qty; DB.inventory.push(o); }
  save(); closeSheet(); render(); toast("Saved"); requestLookup(o.name);
}
let rDraft=null;
function blankPart(){ return {name:"",amount:"",prep:""}; }
function blankItem(){ return {optional:false, alts:[{parts:[blankPart()]}]}; }
function blankSection(){ return {title:"", items:[blankItem()]}; }
function editRecipe(id){
  const r = id?DB.recipes.find(x=>x.id===id):{name:"",category:"Main",servings:4,instructions:"",notes:"",sections:[blankSection()]};
  rDraft={ id:id||null, name:r.name||"", category:r.category||"Main", servings:r.servings||"", instructions:r.instructions||"", notes:r.notes||"", source:r.source||"",
    sections: JSON.parse(JSON.stringify((r.sections&&r.sections.length)?r.sections:[blankSection()])) };
  rDraft.sections.forEach(s=>{ if(!s.items||!s.items.length) s.items=[blankItem()]; s.items.forEach(it=>{ if(!it.alts||!it.alts.length) it.alts=[{parts:[blankPart()]}]; it.alts.forEach(a=>{ if(!a.parts||!a.parts.length) a.parts=[blankPart()]; }); }); });
  openSheet(recipeForm(), ()=>saveRecipe());
}
function recipeForm(){
  const invOpts=DB.inventory.slice().sort((a,b)=>norm(a.name)<norm(b.name)?-1:1).map(i=>`<option value="${esc(i.name)}">`).join("");
  return `<h3>${rDraft.id?"Edit":"Add"} recipe</h3>
    <datalist id="invNames">${invOpts}</datalist>
    ${F("Recipe name","r_name",rDraft.name)}
    <div class="grid2">${Fsel("Category","r_cat",REC_CATS,rDraft.category)}${F("Serves","r_serv",rDraft.servings,"number")}</div>
    <div class="fieldhead">Ingredients</div>

    <div id="secWrap">${secEditorHTML()}</div>
    ${Ftext("Instructions","r_instr",rDraft.instructions)}
    ${Ftext("Notes","r_notes",rDraft.notes)}
    ${F("Source","r_source",rDraft.source)}
    ${saveRow(()=>saveRecipe())}`;
}
function secRerender(){ const w=document.getElementById("secWrap"); if(w){ w.innerHTML=secEditorHTML(); enhanceSelects(w); } }
function secEditorHTML(){
  return rDraft.sections.map((sec,si)=>`
    <div class="sec">
      <div class="sechead">
        <input class="sectitle" placeholder="Section name (optional)" value="${esc(sec.title)}" oninput="rDraft.sections[${si}].title=this.value">
        <span class="reqctrls">${rDraft.sections.length>1?`<button title="move up" onclick="moveSection(${si},-1)">↑</button><button title="move down" onclick="moveSection(${si},1)">↓</button><button title="remove section" onclick="rmSection(${si})">✕</button>`:""}</span>
      </div>
      ${sec.items.map((it,ii)=>reqHTML(si,ii,it)).join("")}
      <div class="addline" onclick="addItem(${si})">+ add ingredient</div>
    </div>`).join("")
    +`<div class="addsec" onclick="addSection()">+ add section</div>`;
}
function reqHTML(si,ii,it){
  let body="";
  it.alts.forEach((alt,ai)=>{
    if(ai>0) body+=`<div class="orline"><span>or</span></div>`;
    alt.parts.forEach((p,pi)=>{ body+=partRowHTML(si,ii,ai,pi,p); });
    if(ai>0 || alt.parts.length>1) body+=`<div class="andline"><span class="linkbtn" onclick="addPart(${si},${ii},${ai})">+ and (combine into this substitute)</span></div>`;
  });
  return `<div class="req">
    <div class="reqbar"><label class="optchk"><input type="checkbox" ${it.optional?"checked":""} onchange="rDraft.sections[${si}].items[${ii}].optional=this.checked"> optional</label><span class="reqctrls"><button title="move up" onclick="moveItem(${si},${ii},-1)">↑</button><button title="move down" onclick="moveItem(${si},${ii},1)">↓</button><button title="remove ingredient" onclick="rmItem(${si},${ii})">✕</button></span></div>
    ${body}
    <div class="orsubline"><span class="linkbtn" onclick="addAlt(${si},${ii})">+ or (substitute / choice)</span></div>
  </div>`;
}
function partRowHTML(si,ii,ai,pi,p){
  const pp=parseAmt(p.amount)||{n:null,unit:""}; const nv=pp.n!=null?pp.n:""; const uv=pp.unit||"";
  const known=UNITS.some(u=>normUnit(u)===normUnit(uv));
  const custom=(uv&&!known)?`<option value="${esc(uv)}" selected>${esc(uv)}</option>`:"";
  const uopts=UNITS.map(u=>`<option value="${esc(u)}"${(normUnit(u)===normUnit(uv)&&(u!==""||uv===""))?" selected":""}>${u===""?"unit":esc(u)}</option>`).join("");
  return `<div class="altrow">
    <span class="orlbl">${pi>0?"+":""}</span>
    <input class="altname" list="invNames" placeholder="ingredient" value="${esc(p.name)}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].name=this.value">
    <input class="altnum" type="number" step="any" placeholder="amt" value="${esc(nv)}" id="pn_${si}_${ii}_${ai}_${pi}" oninput="partAmt(${si},${ii},${ai},${pi})">
    <select class="altunit chevsel" id="pu_${si}_${ii}_${ai}_${pi}" onchange="partAmt(${si},${ii},${ai},${pi})">${custom}${uopts}</select>
    <button class="altx" title="remove" onclick="rmPart(${si},${ii},${ai},${pi})">✕</button>
  </div>
  <div class="partmeta"><input class="altprep" placeholder="prep (optional)" value="${esc(p.prep||'')}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].prep=this.value"><input class="altprep" placeholder="note (optional)" value="${esc(p.note||'')}" oninput="rDraft.sections[${si}].items[${ii}].alts[${ai}].parts[${pi}].note=this.value"></div>`;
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
    items:(sec.items||[]).map(it=>({optional:!!it.optional,alts:(it.alts||[]).map(a=>({parts:(a.parts||[]).filter(p=>p.name&&p.name.trim()).map(p=>({name:p.name.trim(),amount:(p.amount||"").trim(),prep:(p.prep||"").trim(),note:(p.note||"").trim()}))})).filter(a=>a.parts.length)})).filter(it=>it.alts.length)
  })).filter(sec=>sec.items.length);
  if(!sections.length) sections.push({title:"",items:[]});
  const o={name, category:val("r_cat"), servings:val("r_serv"), instructions:val("r_instr").trim(), notes:val("r_notes").trim(), source:val("r_source").trim(), sections};
  if(rDraft.id){ Object.assign(DB.recipes.find(x=>x.id===rDraft.id),o); } else { o.id=uid(); DB.recipes.push(o); }
  save(); closeSheet(); render(); toast("Saved"); allAltNames(o).forEach(requestLookup);
}
function del(kind,id){ const arr=DB[kind]; const it=arr.find(x=>x.id===id); if(!it) return; confirmDialog("Delete \u201c"+(it.name||"this")+"\u201d?","Delete",function(){ DB[kind]=DB[kind].filter(x=>x.id!==id); save(); closeSheet(); render(); toast("Deleted"); }); }

function F(label,id,v,type){ return `<div class="field"><label>${label}</label><input id="${id}" type="${type||'text'}" value="${esc(v)}"></div>`; }
function Fdate(label,id,v){ return `<div class="field"><label>${label}</label><input id="${id}" type="date" value="${esc(v)}"></div>`; }
function Ftext(label,id,v){ return `<div class="field"><label>${label}</label><textarea id="${id}">${esc(v)}</textarea></div>`; }
function Fsel(label,id,opts,cur){ return `<div class="field"><label>${label}</label><select class="chevsel" id="${id}">${opts.map(o=>`<option ${o===cur?"selected":""}>${esc(o)}</option>`).join("")}</select></div>`; }
function saveRow(fn){ window.__save=fn; return `<div class="btnrow"><button class="btn ghost" onclick="closeSheet()">Cancel</button><button class="btn primary" onclick="window.__save()">Save</button></div>`; }
function val(id){ const el=document.getElementById(id); return el?el.value:""; }
function today(){ return isoOf(new Date()); }   // local date (not UTC)

/* ============================ SHEET / TOAST / MENU ============================ */
let sheetGuard=null;
function openSheet(html,guard){ sheetGuard=guard||null; $("#sheet").innerHTML='<div class="sheet-scroll">'+html+'</div>'; enhanceSelects($("#sheet")); enhanceDates($("#sheet")); $("#scrim").classList.add("show"); }
function closeSheet(){ sheetGuard=null; openRecipeId=null; cookOpen=false; $("#scrim").classList.remove("show"); }
function confirmDialog(msg,yesLabel,onYes){
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg"></div><div class="btnrow"><button class="btn ghost" id="cfno">Cancel</button><button class="btn danger" id="cfyes"></button></div>';
  box.querySelector(".cfmsg").textContent=msg;
  const y=box.querySelector("#cfyes"); y.textContent=yesLabel||"Delete"; y.onclick=function(){ closeConfirm(); onYes(); };
  box.querySelector("#cfno").onclick=closeConfirm;
  $("#confirm").classList.add("show");
}
function closeConfirm(){ $("#confirm").classList.remove("show"); }
function askSave(){
  const box=$("#confirmBox");
  box.innerHTML='<div class="cfmsg">Save your changes?</div><div class="btnrow cfsave3"><button class="btn ghost" id="cfkeep">Keep editing</button><button class="btn danger" id="cfdiscard">Discard</button><button class="btn primary" id="cfsave">Save</button></div>';
  box.querySelector("#cfkeep").onclick=closeConfirm;
  box.querySelector("#cfdiscard").onclick=function(){ closeConfirm(); sheetGuard=null; closeSheet(); };
  box.querySelector("#cfsave").onclick=function(){ const g=sheetGuard; closeConfirm(); if(g) g(); };
  $("#confirm").classList.add("show");
}
$("#scrim").onclick=e=>{ if(e.target.id==="scrim"){ if(sheetGuard) askSave(); else closeSheet(); } };
$("#confirm").onclick=e=>{ if(e.target.id==="confirm") closeConfirm(); };
let toastT;
function toast(m){ const t=$("#toast"); t.textContent=m; t.classList.add("show"); clearTimeout(toastT); toastT=setTimeout(hideToast,1900); }
function hideToast(){ $("#toast").classList.remove("show"); }

$("#fab").onclick=()=>{ if(TAB==="prepped")editPrep(null); else if(TAB==="inventory")editInv(null); else if(TAB==="recipes")editRecipe(null); };

$("#menuBtn").onclick=e=>{ e.stopPropagation(); $("#menu").classList.toggle("show"); };
document.body.onclick=()=>$("#menu").classList.remove("show");
$("#menu").onclick=e=>{ e.stopPropagation(); const a=e.target.dataset.act; if(!a)return; $("#menu").classList.remove("show");
  if(a==="export")doExport(); if(a==="exporttxt")doExportTxt(); if(a==="import")$("#fileInput").click(); if(a==="about")showAbout(); };
function doExport(){ const blob=new Blob([JSON.stringify(DB,null,2)],{type:"application/json"});
  const url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download="mindys-kitchen-backup-"+today()+".json"; a.click(); URL.revokeObjectURL(url); toast("Backup downloaded"); }
function doExportTxt(){
  const L=[], line=x=>L.push(x); const by=(a,b)=>((a.name||"").toLowerCase()<(b.name||"").toLowerCase()?-1:1);
  line("MINDY'S KITCHEN"); line("saved "+fmtDate(today())); line("");
  line("PREPPED FOOD ("+DB.prepped.length+")"); line("-------------------------");
  DB.prepped.slice().sort(by).forEach(p=>{ line("- "+p.name+"  \u2014  "+fmtQty(p.servings)+" servings"+(p.category?", "+p.category:"")+(p.location?", "+p.location:"")+(p.dateMade?", made "+fmtDate(p.dateMade):"")+(p.bestBy?", best by "+fmtDate(p.bestBy):"")); if(p.notes) line("    note: "+p.notes); });
  line(""); line("INVENTORY ("+DB.inventory.length+")"); line("-------------------------");
  DB.inventory.slice().sort(by).forEach(i=>{ line("- "+i.name+"  \u2014  "+fmtQty(i.qty)+" "+(i.unit||"")+(i.category?"  ["+i.category+"]":"")+(i.location?" \u00b7 "+i.location:"")+(i.dateIn?" \u00b7 bought "+fmtDate(i.dateIn):"")+(i.bestBy?" \u00b7 best by "+fmtDate(i.bestBy):"")); if(i.notes) line("    note: "+i.notes); });
  line(""); line("RECIPES ("+DB.recipes.length+")"); line("-------------------------");
  DB.recipes.slice().sort(by).forEach(r=>{ line(""); line(r.name.toUpperCase()+(r.category?"   ("+r.category+")":"")+(r.servings?"   \u00b7 serves "+r.servings:"")); if(r.source) line("  source: "+r.source);
    (r.sections||[]).forEach(sec=>{ if(sec.title) line("  ["+sec.title+"]"); (sec.items||[]).forEach(it=>{ const lbl=(it.alts||[]).map(a=>(a.parts||[]).map(p=>p.name+(p.amount?" ("+p.amount+")":"")+(p.prep?", "+p.prep:"")+(p.note?" [note: "+p.note+"]":"")).join(" + ")).join("  OR  "); line("  - "+lbl+(it.optional?"  (optional)":"")); }); });
    if(r.instructions){ line("  Instructions:"); r.instructions.split(/\n/).forEach(t=>line("    "+t)); }
    if(r.notes) line("  Notes: "+r.notes);
  });
  const blob=new Blob([L.join("\n")],{type:"text/plain"}), url=URL.createObjectURL(blob), a=document.createElement("a");
  a.href=url; a.download="mindys-kitchen-"+today()+".txt"; a.click(); URL.revokeObjectURL(url); toast("Readable list downloaded"); }
$("#fileInput").onchange=e=>{ const f=e.target.files[0]; if(!f)return; const rd=new FileReader();
  rd.onload=()=>{ try{ const d=JSON.parse(rd.result);
    if(!d.prepped||!d.inventory||!d.recipes) throw 0;
    if(!confirm("This will replace ALL current data with the backup file. Continue?")) return;
    d.prepped.forEach(x=>x.id=x.id||uid()); d.inventory.forEach(x=>x.id=x.id||uid()); d.recipes.forEach(x=>x.id=x.id||uid());
    DB=d; save(); render(); toast("Restored from backup"); }catch(err){ toast("That file didn't look right"); } };
  rd.readAsText(f); e.target.value=""; };
function showAbout(){ openSheet(`<h3>About &amp; sync</h3>
  <div class="rd-steps">Your data lives in a file called <b>kitchen_data.json</b> on your PC &mdash; not in the browser. Clearing your browser cache will <b>not</b> delete anything.

Your phone and PC both read that one file over your home WiFi, so they always match. Keep <b>server.py</b> running on the PC while you use the app.

Use <b>Back up</b> now and then to save a copy somewhere safe (or just copy kitchen_data.json).</div>
  <div class="btnrow"><button class="btn primary" onclick="closeSheet()">Got it</button></div>`); }

/* ---- instruction timers ---- */
function parseTimers(txt){
  return txt.replace(/(\d+(?:\.\d+)?)(?:\s*[\u2013-]\s*\d+(?:\.\d+)?)?\s*(hours?|hrs?|hr|minutes?|mins?|min|seconds?|secs?|sec)\b/gi,
    function(m,n1,unit){ const n=parseFloat(n1); const u=unit.toLowerCase(); let sec = u[0]==="h"?n*3600 : u[0]==="m"?n*60 : n; sec=Math.round(sec);
      const label=m.replace(/['"\\]/g,"");
      return '<span class="timer" onclick="startTimer('+sec+',\''+label+'\')">'+m+'</span>'; });
}
let TMR={remain:0,total:0,iv:null,label:"",paused:false};
function fmtClock(s){ s=Math.max(0,Math.round(s)); const m=Math.floor(s/60), ss=s%60; return m+":"+(ss<10?"0":"")+ss; }
function startTimer(sec,label){ if(!sec||sec<=0) return; clearInterval(TMR.iv); TMR={remain:sec,total:sec,label:label||"Timer",paused:false,iv:null}; TMR.iv=setInterval(tick,1000); renderTimer(); }
function tick(){ if(TMR.paused) return; TMR.remain--; if(TMR.remain<=0){ TMR.remain=0; clearInterval(TMR.iv); TMR.iv=null; timerDone(); } renderTimer(); }
function pauseTimer(){ TMR.paused=!TMR.paused; renderTimer(); }
function stopTimer(){ clearInterval(TMR.iv); TMR.iv=null; TMR.remain=0; TMR.total=0; renderTimer(); }
function timerDone(){ beep(); }
function renderTimer(){ const b=$("#timerBar"); if(!b) return;
  if(!TMR.total){ b.className=""; b.innerHTML=""; return; }
  const done=TMR.remain<=0; b.className="show"+(done?" done":"");
  b.innerHTML='<span class="tlabel">'+esc(TMR.label)+'</span><span class="tclock">'+(done?"Time\u2019s up!":fmtClock(TMR.remain))+'</span>'
    +(done?'<button class="tbtn" id="tdismiss">Dismiss</button>':'<button class="tbtn" id="tpause">'+(TMR.paused?"Resume":"Pause")+'</button><button class="tbtn" id="tstop">Stop</button>');
  const p=b.querySelector("#tpause"); if(p) p.onclick=pauseTimer;
  const st=b.querySelector("#tstop"); if(st) st.onclick=stopTimer;
  const d=b.querySelector("#tdismiss"); if(d) d.onclick=stopTimer;
}
function beep(){ try{ const AC=window.AudioContext||window.webkitAudioContext; const ac=new AC(); let t=ac.currentTime;
  for(let k=0;k<3;k++){ const o=ac.createOscillator(),g=ac.createGain(); o.type="sine"; o.frequency.value=880; o.connect(g); g.connect(ac.destination);
    g.gain.setValueAtTime(0.0001,t); g.gain.exponentialRampToValueAtTime(0.28,t+0.02); g.gain.exponentialRampToValueAtTime(0.0001,t+0.35); o.start(t); o.stop(t+0.37); t+=0.5; } }catch(e){} }
/* ---- custom dropdown: enhance native <select.chevsel> with a styled control ---- */
function enhanceSelects(root){
  closeCsel();
  (root||document).querySelectorAll("select.chevsel:not([data-enh])").forEach(function(sel){
    sel.dataset.enh="1";
    const btn=document.createElement("button"); btn.type="button"; btn.className=sel.className+" csel";
    const lab=document.createElement("span"); lab.className="csel-lab"; btn.appendChild(lab);
    const setLabel=function(){ const o=sel.options[sel.selectedIndex]; lab.textContent=o?o.text:""; };
    setLabel(); sel.__setLabel=setLabel; sel.addEventListener("change", setLabel);
    btn.addEventListener("click", function(e){ e.preventDefault(); e.stopPropagation(); openCsel(sel, btn); });
    sel.style.display="none"; sel.parentNode.insertBefore(btn, sel);
  });
}
let _cselActive=null;
function openCsel(sel, btn){
  if(_cselActive && _cselActive.btn===btn){ closeCsel(); return; }
  closeCsel();
  const pop=document.createElement("div"); pop.className="cselpop";
  Array.from(sel.options).forEach(function(o,i){
    const it=document.createElement("div"); it.className="cselopt"+(i===sel.selectedIndex?" sel":""); it.textContent=o.text;
    it.addEventListener("click", function(e){ e.stopPropagation(); if(sel.selectedIndex!==i){ sel.selectedIndex=i; sel.dispatchEvent(new Event("change",{bubbles:true})); } if(sel.__setLabel) sel.__setLabel(); closeCsel(); });
    pop.appendChild(it);
  });
  document.body.appendChild(pop);
  const r=btn.getBoundingClientRect();
  pop.style.minWidth=r.width+"px";
  const pw=pop.offsetWidth;
  pop.style.left=Math.max(8, Math.min(r.left, window.innerWidth-pw-8))+"px";
  pop.style.top=(r.bottom+4)+"px";
  const ph=pop.offsetHeight;
  if(r.bottom+4+ph > window.innerHeight-8 && r.top-4-ph > 8) pop.style.top=(r.top-4-ph)+"px";
  const selEl=pop.querySelector(".cselopt.sel"); if(selEl && selEl.scrollIntoView) selEl.scrollIntoView({block:"nearest"});
  _cselActive={pop:pop, btn:btn};
  setTimeout(function(){ document.addEventListener("mousedown",_cselOutside,true); document.addEventListener("touchstart",_cselOutside,true); },0);
}
function _cselOutside(e){ if(_cselActive && !_cselActive.pop.contains(e.target)) closeCsel(); }
function closeCsel(){ if(_cselActive){ _cselActive.pop.remove(); _cselActive=null; document.removeEventListener("mousedown",_cselOutside,true); document.removeEventListener("touchstart",_cselOutside,true); } }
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
    btn.addEventListener("click", function(e){ e.preventDefault(); e.stopPropagation(); openCal(inp, btn); });
    inp.style.display="none"; inp.parentNode.insertBefore(btn, inp);
  });
}
let _calActive=null;
function openCal(inp, btn){
  if(_calActive && _calActive.inp===inp){ closeCal(); return; }
  closeCal();
  const base=inp.value?new Date(inp.value+"T00:00:00"):new Date();
  let vy=base.getFullYear(), vm=base.getMonth(), view="day", ydec=vy-(vy%12);
  const MON3=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  const now=new Date(), tY=now.getFullYear(), tM=now.getMonth(), tISO=isoOf(now);
  const pop=document.createElement("div"); pop.className="calpop";
  function place(){ const r=btn.getBoundingClientRect(), w=284; pop.style.width=w+"px"; pop.style.left=Math.max(8,Math.min(r.left,window.innerWidth-w-8))+"px"; pop.style.top=(r.bottom+4)+"px"; const ph=pop.offsetHeight; if(r.bottom+4+ph>window.innerHeight-8 && r.top-4-ph>8) pop.style.top=(r.top-4-ph)+"px"; }
  function head(title){ return '<div class="calhead"><button type="button" class="calnav" data-nav="-1">‹</button>'+title+'<button type="button" class="calnav" data-nav="1">›</button></div>'; }
  function drawDays(){
    const s2=new Date(vy,vm,1).getDay(), dim=new Date(vy,vm+1,0).getDate();
    let h=head('<button type="button" class="caltitle" data-view="month" title="Pick month / year">'+MONTHS[vm]+' '+vy+'</button>');
    h+='<div class="calgrid caldow">'+["S","M","T","W","T","F","S"].map(function(d){return '<div class="caldow-c">'+d+'</div>';}).join("")+'</div><div class="calgrid">';
    for(let d=1;d<=dim;d++){ const iso=isoOf(new Date(vy,vm,d)); const st=(d===1&&s2>0)?' style="grid-column:'+(s2+1)+'"':''; h+='<div class="calcell'+(inp.value===iso?' sel':'')+(iso===tISO?' today':'')+'" data-iso="'+iso+'"'+st+'>'+d+'</div>'; }
    h+='</div><div class="calfoot"><button type="button" class="linkbtn" data-act="clear">Clear</button><button type="button" class="linkbtn" data-act="today">Today</button></div>';
    return h;
  }
  function drawMonths(){
    let h=head('<button type="button" class="caltitle" data-view="year" title="Pick year">'+vy+'</button>');
    h+='<div class="calgrid3">';
    for(let m=0;m<12;m++){ h+='<div class="calbig'+(m===vm?' sel':'')+((vy===tY&&m===tM)?' today':'')+'" data-month="'+m+'">'+MON3[m]+'</div>'; }
    return h+'</div>';
  }
  function drawYears(){
    let h=head('<div class="caltitle caltitle-static">'+ydec+' – '+(ydec+11)+'</div>');
    h+='<div class="calgrid3">';
    for(let i=0;i<12;i++){ const y=ydec+i; h+='<div class="calbig'+(y===vy?' sel':'')+((y===tY)?' today':'')+'" data-year="'+y+'">'+y+'</div>'; }
    return h+'</div>';
  }
  function draw(){ pop.innerHTML = view==="day"?drawDays() : view==="month"?drawMonths() : drawYears(); }
  function commit(){ inp.dispatchEvent(new Event("change",{bubbles:true})); if(inp.__setLabel) inp.__setLabel(); closeCal(); }
  draw(); document.body.appendChild(pop); place();
  pop.addEventListener("click", function(e){
    const nav=e.target.closest(".calnav");
    if(nav){ const d=parseInt(nav.dataset.nav,10);
      if(view==="day"){ vm+=d; if(vm<0){vm=11;vy--;} if(vm>11){vm=0;vy++;} }
      else if(view==="month"){ vy+=d; }
      else { ydec+=d*12; }
      draw(); place(); return; }
    const vv=e.target.closest("[data-view]");
    if(vv){ if(vv.dataset.view==="month") view="month"; else { view="year"; ydec=vy-(vy%12); } draw(); place(); return; }
    const mm=e.target.closest("[data-month]"); if(mm){ vm=parseInt(mm.dataset.month,10); view="day"; draw(); place(); return; }
    const yy=e.target.closest("[data-year]"); if(yy){ vy=parseInt(yy.dataset.year,10); view="month"; draw(); place(); return; }
    const act=e.target.closest("[data-act]"); if(act){ inp.value=(act.dataset.act==="today")?isoOf(new Date()):""; commit(); return; }
    const cell=e.target.closest(".calcell[data-iso]"); if(cell){ inp.value=cell.dataset.iso; commit(); }
  });
  _calActive={pop:pop, inp:inp, btn:btn};
  setTimeout(function(){ document.addEventListener("mousedown",_calOutside,true); document.addEventListener("touchstart",_calOutside,true); },0);
}
function _calOutside(e){ if(_calActive && !_calActive.pop.contains(e.target)) closeCal(); }
function closeCal(){ if(_calActive){ _calActive.pop.remove(); _calActive=null; document.removeEventListener("mousedown",_calOutside,true); document.removeEventListener("touchstart",_calOutside,true); } }
window.addEventListener("scroll", function(e){ if(_calActive && e.target===_calActive.pop) return; closeCal(); }, true);
window.addEventListener("resize", closeCal);
boot();
