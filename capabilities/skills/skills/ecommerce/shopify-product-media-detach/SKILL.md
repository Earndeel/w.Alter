---
name: shopify-product-media-detach
description: Use when Monsieur wants to remove a video or image from a Shopify product gallery without deleting the underlying file, especially on Sir Edmund.
---

## Identify the product and media

Work from the existing authenticated Shopify helper. Do not extract or persist credentials.

```bash
cd /projects/elie/sir-edmund
head -60 tools/shopify.py
sed -n '68,130p' site/theme/sections/main-product.liquid
```

Use `python3` with `sys.path.insert(0,'tools'); import shopify`. The helper uses the Walter Secrets grant `shopify-sir-edmund` and caches its access token in process memory.

Query the current gallery before modifying it. Substitute the requested handle; never reuse a media ID from an earlier job.

```python
import sys,json
sys.path.insert(0,'tools')
import shopify
q='''query($h:String!){productByHandle(handle:$h){id title media(first:100){nodes{id mediaContentType alt ... on Video{filename fileStatus duration}} pageInfo{hasNextPage endCursor}}}}'''
r=shopify.gql(q,{'h':'collier-laurel'})
print(json.dumps(r,ensure_ascii=False,indent=2))
```

Check for GraphQL errors, paginate if necessary, and identify the exact product and media GIDs. Record the complete ordered gallery, particularly the first item and its intended successor. Check whether the theme renders the video separately from the product gallery.

## Back up before detaching

Create a dated directory under `/user/Lucas/backups/changes/` and save the ordered gallery metadata and original media there. For a video, query its original source:

```graphql
query($id:ID!){node(id:$id){... on Video{id alt filename fileStatus duration originalSource{url fileSize} sources{url width height}}}}
```

Download `originalSource.url` directly from the response in memory using Python `urllib.request`, without printing or saving signed URLs. Check that the downloaded file is nonempty and matches `fileSize` when available. Preserve the original Shopify file as well. Stop if the requested media cannot be identified unambiguously.

## Remove only the product reference

After Monsieur authorizes removal, use `fileUpdate` with `referencesToRemove`, not `fileDelete`. Set `P` and `V` to the freshly verified product and media GIDs.

```python
mutation='''mutation($f:[FileUpdateInput!]!){fileUpdate(files:$f){files{id fileStatus} userErrors{field message}}}'''
r=shopify.gql(mutation,{'f':[{'id':V,'referencesToRemove':[P]}]})
print(json.dumps(r,ensure_ascii=False,indent=2))
```

Require no top-level GraphQL errors and an empty `userErrors` list. Re-query the product gallery and the media node independently. Confirm the target is absent from the product, the other items retain their relative order, and the file still exists in Shopify. A `READY` file status alone does not prove detachment.

## Verify the actual storefront

Open `https://sir-edmund.com/products/<handle>` in fresh Playwright Chromium contexts. Use both tested viewport configurations:

```python
for label,w,h,d in [('pc',1440,900,1),('tel',390,844,2)]:
    ctx=browser.new_context(viewport={'width':w,'height':h},device_scale_factor=d,is_mobile=label=='tel',locale='fr-FR')
    page=ctx.new_page()
    page.goto(url,wait_until='load')
```

Wait for gallery initialization, image decoding and reveal animations before capturing screenshots. Inspect the first visible media, thumbnails and remaining gallery on both devices. If the removed video was first, explicitly verify that the intended photograph now opens the page. Do not infer success from the Admin response alone.

Record the removal, backup location, retained Shopify file and resulting gallery order in the project README. Report that the file was detached rather than deleted. If restoration is requested later, use `referencesToAdd` with the saved product GID and verify gallery order separately; reattaching does not guarantee the former position.
