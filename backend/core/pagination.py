"""Opt-in pagination: no limit param -> legacy plain list (existing clients
unchanged); limit passed -> {items,total,limit,offset,has_more}."""
from fastapi import HTTPException
def page_params(limit, offset):
    if limit is None: return None, 0
    if limit < 1 or limit > 1000: raise HTTPException(400, "limit must be 1..1000")
    if offset < 0: raise HTTPException(400, "offset must be >= 0")
    return limit, offset
async def paginate(collection, q, sort_field, sort_dir, limit, offset, legacy_cap=500):
    limit, offset = page_params(limit, offset)
    cur = collection.find(q, {"_id": 0}).sort(sort_field, sort_dir)
    if limit is None:
        return await cur.to_list(legacy_cap)
    total = await collection.count_documents(q)
    items = await cur.skip(offset).limit(limit).to_list(limit)
    return {"items": items, "total": total, "limit": limit, "offset": offset,
            "has_more": offset + len(items) < total}
