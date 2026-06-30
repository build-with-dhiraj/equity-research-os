#!/usr/bin/env python3
"""L2+L3 specialization pass: tag each atomic with entities + equity-research scope.

One Azure GPT-4.1 call per atomic extracts:
  - entities      : companies/people/named-concepts this principle names or exemplifies
  - applies_to_filter : which v2 filters it informs (circle/moat/owner-earnings/management/margin-of-safety/opportunity-cost)
  - applies_to_model  : which business models it's most relevant to (consumer-brand/bank/commodity-cyclical/capital-goods/platform/utility-psu/insurance/general)

Writes those into the atomic's frontmatter (entities as [[slug]] wikilinks) and
creates/updates entity hub-notes in vault/entities/<slug>.md. Idempotent: skips
notes that already have `applies_to_model`. Resumable.

Usage:
  set -a && source /Users/Dhiraj/dev/invest/.env && set +a
  python3 data/scripts/40_entity_checklist_layer.py --limit 40
  python3 data/scripts/40_entity_checklist_layer.py --all
  python3 data/scripts/40_entity_checklist_layer.py --grep bank --limit 50
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path
ROOT = Path("/Users/Dhiraj/dev/invest"); sys.path.insert(0, str(ROOT / "data/scripts"))
from azure_llm import chat  # noqa: E402

ATOMIC = sorted(ROOT.glob("vault/mentors/*/atomic/*.md"))
ENTITIES_DIR = ROOT / "vault/entities"
FILTERS = {"circle","moat","owner-earnings","management","margin-of-safety","opportunity-cost"}
MODELS = {"consumer-brand","bank","commodity-cyclical","capital-goods","platform","utility-psu","insurance","general"}

def slug(s): return re.sub(r"[^a-z0-9]+","-",s.lower()).strip("-")[:60]
def split_fm(t):
    if not t.startswith("---"): return None,t
    e=t.find("\n---",3); return t[3:e].strip(),t[e+4:]
def claim_of(body):
    m=re.search(r"^#\s+(.+)$",body,re.M); return m.group(1).strip() if m else ""

PROMPT = """You are building a knowledge graph for a Buffett/Munger EQUITY-RESEARCH brain. Given one atomic principle, return STRICT JSON:
{"entities": [{"name":"Canonical Name","type":"company|person|concept"}], "applies_to_filter": [...], "applies_to_model": [...]}
- entities: proper nouns (companies like Coca-Cola, Wells Fargo, See's Candies; people like Ben Graham) AND reusable named concepts (e.g. owner-earnings, float, the-inevitables, deposit-franchise). Only what the principle actually names or clearly exemplifies. [] if purely abstract.
- applies_to_filter: subset of [circle, moat, owner-earnings, management, margin-of-safety, opportunity-cost]. Which investing filters does this principle inform? [] if none.
- applies_to_model: subset of [consumer-brand, bank, commodity-cyclical, capital-goods, platform, utility-psu, insurance, general]. Use "general" if it applies to any business; name specific models only when the principle is specifically about them (e.g. a bank-leverage principle -> ["bank"]). platform = network-effects / marketplace / exchange / depository / RTA / clearing / winner-take-most digital-or-financial infrastructure (value is in the rails, not the storefront); franchise / multi-unit / local-adaptation businesses are consumer-brand or capital-goods, NOT platform.
Return ONLY the JSON object."""

def extract(claim, themes):
    out = chat([{"role":"system","content":PROMPT},
                {"role":"user","content":f"PRINCIPLE: {claim}\nTHEMES: {themes}"}],
               temperature=0.1, max_tokens=600)
    m=re.search(r"\{.*\}",out,re.S)
    d=json.loads(m.group(0)) if m else {}
    ents=[{"name":e["name"].strip(),"type":e.get("type","concept")} for e in d.get("entities",[]) if e.get("name")]
    flt=[f for f in d.get("applies_to_filter",[]) if f in FILTERS]
    mdl=[m for m in d.get("applies_to_model",[]) if m in MODELS] or ["general"]
    return ents, flt, mdl

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--limit",type=int,default=40)
    ap.add_argument("--all",action="store_true"); ap.add_argument("--grep",default="")
    a=ap.parse_args()
    ENTITIES_DIR.mkdir(exist_ok=True)
    ent_index={}  # slug -> {name,type,notes:set}
    # preload existing entity notes
    for ef in ENTITIES_DIR.glob("*.md"):
        fm,_=split_fm(ef.read_text());
        nm=re.search(r'display_name:\s*"?(.*?)"?\s*$',fm or "",re.M); ty=re.search(r'entity_type:\s*(\S+)',fm or "")
        ent_index[ef.stem]={"name":nm.group(1) if nm else ef.stem,"type":ty.group(1) if ty else "concept","notes":set()}
    cands=[]
    for p in ATOMIC:
        t=p.read_text(); fm,body=split_fm(t)
        if fm and "applies_to_model:" in fm: continue          # idempotent
        if a.grep and a.grep.lower() not in t.lower(): continue
        cands.append(p)
    todo=cands if a.all else cands[:a.limit]
    print(f"eligible: {len(cands)} | processing: {len(todo)}",flush=True)
    done=0
    for p in todo:
        t=p.read_text(); fm,body=split_fm(t); claim=claim_of(body)
        themes=(re.search(r"themes:\s*(\[.*?\])",fm or "") or [None,""])[1] if fm else ""
        try: ents,flt,mdl=extract(claim,themes)
        except Exception as e: print(f"  ! {p.stem}: {str(e)[:60]}"); continue
        ent_slugs=[]
        for e in ents:
            s=slug(e["name"]); ent_slugs.append(s)
            ent_index.setdefault(s,{"name":e["name"],"type":e["type"],"notes":set()})["notes"].add(p.stem)
        # merge into frontmatter (before closing ---)
        add=[]
        if ent_slugs: add.append("entities: ["+", ".join(f'"[[{s}]]"' for s in ent_slugs)+"]")
        add.append("applies_to_filter: "+json.dumps(flt))
        add.append("applies_to_model: "+json.dumps(mdl))
        new_fm=(fm.rstrip()+"\n"+"\n".join(add)) if fm else "\n".join(add)
        p.write_text("---\n"+new_fm+"\n---"+body)
        done+=1
        if done%10==0: print(f"  {done}/{len(todo)}",flush=True)
    # write/update entity hub notes
    for s,info in ent_index.items():
        if not info["notes"]: continue
        ef=ENTITIES_DIR/f"{s}.md"
        links="\n".join(f"- [[{n}]]" for n in sorted(info["notes"]))
        ef.write_text(f"""---
note_type: entity
entity_type: {info['type']}
display_name: "{info['name']}"
---

# {info['name']}

Principles that name or exemplify this {info['type']}:

{links}
""")
    print(json.dumps({"tagged":done,"entities":sum(1 for i in ent_index.values() if i['notes'])},indent=2))

if __name__=="__main__": main()
