---
name: sir-edmund-shopify-theme
description: Use when editing, deploying, or validating the shared Shopify theme for Sir Edmund, especially product-gallery controls on desktop and mobile.
---

## Edit and deploy shared assets
1. Work from `/projects/elie/sir-edmund`. Product pages load the shared assets in `site/theme/assets/base.css` and `site/theme/assets/theme.js`. For a gallery-wide change, edit the shared assets rather than copying the fix into every product page. Inspect the current code and any page-specific handlers before adding a shared listener; use a page with existing handlers, such as Mayfair, as a regression check.
2. Keep the gallery contract: dots support mouse and keyboard; the first dot relaunches the film; other dots select their matching views. Keep active and inactive dots the same size, with a filled active dot and hollow inactive dots. Do not reintroduce the active scale transform.
3. Confirm the intended live theme before writing. The live theme used in this session was `212741194060`. Once the target is confirmed and deployment is authorized, run `cd /projects/elie/sir-edmund/tools && walter-python push_theme.py 212741194060 ../site/theme/assets/base.css ../site/theme/assets/theme.js`. For a CSS-only change, omit the JS argument. Read the uploader output and check its exit status; do not hide failures behind `tail`.
4. Verify what the public page actually loads, not just what the uploader reported. For the dot styling, run `curl -fsS https://sir-edmund.com/products/clarence | grep -oE '//sir-edmund.com/cdn/shop/t/[0-9]+/assets/base.css\?v=[0-9]+' | head -1 | xargs -r -I{} curl -fsS "https:{}" | grep -oE '\.pdx__dots span\.is-active *\{[^}]*\}'`. Check the returned declaration against the intended change. No output is not a pass: inspect the page's stylesheet URL and response if the pattern no longer matches.

## Verify real gallery interaction
1. Start with Clarence at 1440×900 and at 390 px wide. For a quick probe, use `B=/opt/walter-core/bin/walter-browser; "$B" -e chromium -s se-gallery-qa new; "$B" -e chromium -s se-gallery-qa nav https://sir-edmund.com/products/clarence`. Wait for `[data-gallery]` and `[data-gallery-dots]` before probing. If the browser reports `Execution context was destroyed`, wait for navigation to settle; reopen a fresh named session if commands keep timing out.
2. Before changing CSS or JS to fix an apparently dead click, hit-test the center of the target dot with `getBoundingClientRect()` and `document.elementFromPoint(x,y)`. Check the returned element and its ancestors. On a fresh visit, Shopify's `.shopify-pc__banner__dialog` can cover the dots and intercept clicks. Dismiss the consent dialog normally in the test browser, then hit-test again. A DOM `.click()` on the dot is not proof that a user can reach it.
3. Use real pointer clicks and keyboard activation. Jump between nonadjacent non-first dots in both directions so the film's automatic advance cannot masquerade as a working handler. After the scroll settles, check both the `.is-active` index in `[data-gallery-dots] span` and the visible view in `[data-gallery]`; for the current equal-width gallery, the zero-based view index is `Math.round(g.scrollLeft / g.clientWidth)`. Test the first dot's film behavior separately. A changed scroll position alone does not prove the active marker updated.
4. If screenshots stall after fonts finish loading, avoid full-page captures. In Playwright, capture only the bounding box of `[data-gallery-dots]` with `page.screenshot(clip=box, animations="disabled", timeout=90000)`. If needed, hide `.pdx__3d,[data-bague-3d],model-viewer,canvas` with a temporary test-page style; do not ship it. Hiding 3D alone did not reliably fix screenshot timeouts. Record interaction results before capturing so a compositor stall does not erase them.
5. Record the deployed files, the pages and viewports actually tested, and any outstanding checks in `/projects/elie/sir-edmund/README.md`. Distinguish shared deployment coverage from individual page testing.

## Style Shopify customer accounts and connect the account subdomain

- Treat hosted sign-in, customer accounts, and checkout as separate from the storefront Liquid theme. Use the Shopify checkout and accounts editor for the active configuration. Before changing global branding, confirm that checkout should change too: accounts and checkout share those settings.
- From the VM, reuse the signed-in Shopify session: `B=/opt/walter-core/bin/walter-browser; timeout 90 "$B" -s shopify-se nav 'https://admin.shopify.com/store/fibgvb-e3/settings/customer_accounts'`. Inspect the actual editor state with `timeout 60 "$B" -s shopify-se eval 'document.body.innerText'` and capture it with `timeout 60 "$B" -s shopify-se shot /tmp/se-account-editor.png`. Locate visible controls by label; do not reuse pixel coordinates from previous screenshots.
- Style sign-in separately: use the obsidian background (`#151513`), ivory logo, Cormorant headings, champagne links, and the Maison portrait as the desktop right-side image. In global Settings, apply the matching branding to the shared header, buttons, and checkout; use the ivory logo and a header logo max width of 170. Save and confirm the editor reports `Changes saved`.
- Use the editor's page picker to inspect Orders and Profile independently. If the page body is dark but the header is white, open **Sections → Header** on the account page and set its background to obsidian; global branding alone did not change that header and the ivory logo disappeared against it. Check the account page's **Main** section too. Save again, then inspect Orders, Profile, and checkout in the editor and verify the real sign-in page at desktop and mobile widths. Leave the purple **Continue with Shop** button alone unless Monsieur explicitly approves disabling Shop Pay.
- To connect the hostname, return to Customer accounts settings, choose **Change domain**, select `account.sir-edmund.com`, and open **Manual setup**. Confirm Shopify's current DNS instructions before editing DNS; the requested record was `CNAME account → shops.myshopify.com`. In IONOS, inspect the existing records first and change only the `account` hostname. Use the signed-in browser route where available; if IONOS stops at verification, keep that session open and ask for fresh verification. Do not record the code in the skill or project files.
- After saving DNS, check `dig +short CNAME account.sir-edmund.com`; expect `shops.myshopify.com.`. Then verify the domain in Shopify, make it primary if Shopify has not already done so, and follow the storefront account link in a fresh browser session to check HTTPS and the rendered sign-in page. Report the stages separately: selecting the domain in Shopify is not proof that DNS, TLS, or routing works.
- Record the verified state and blockers in `/projects/elie/sir-edmund/README.md`. At the end of the source session, styling had been saved and live sign-in checked at desktop and mobile widths; the hostname had been selected in Shopify, but IONOS verification was still pending and no DNS change was confirmed.

## Deploy and verify FR/EN storefront changes

- Work from `cd /projects/elie/sir-edmund`. Read the `## Langues` section of `README.md` and inspect `site/theme/snippets/langues.liquid` and `site/theme/sections/main-product.liquid` before editing. French is the primary locale; English uses `/en/…`. Preserve the cart icon, the desktop FR/EN switcher, and the mobile menu language choice.
- Back up every theme asset you will push, and capture a baseline of the French storefront before changing shared Liquid. Never use `open(path, 'w').write(transform(open(path).read()))`: the first `open` truncates the source before the read. Read and transform first, write to a sibling temporary file, check the diff and expected Liquid markers, then replace the original. For `main-product.liquid`, investigate any unexpected size drop or loss of `data-product-json` before deploying. Keep the original backup until live verification passes.
- Snapshot product pages one locale at a time, with bounded concurrency (start at 3–4 workers). Save the HTTP status, effective URL, and rendered locale alongside each snapshot. Retry missing or suspiciously short product captures at lower concurrency; do not count throttled or empty captures as regressions or successful checks. Compare the French captures against the baseline, allowing only intended changes.
- Fetch snapshots with a matching language header. For example: `curl -fsSL --max-time 20 -H 'Accept-Language: en' -o /tmp/sir-edmund-kew-en.html -w '%{http_code} %{url_effective}\n' https://sir-edmund.com/en/products/kew`. Confirm the final URL and rendered locale before interpreting the content. Separately diagnose direct English navigation from a French browser without following redirects: `curl -sS --max-time 20 -o /dev/null -w '%{http_code} %{redirect_url}\n' -H 'Accept-Language: fr' https://sir-edmund.com/en/products/kew`. A French capture filed under an English URL can produce false untranslated-copy and viewer-key failures.
- In fresh desktop and mobile Playwright contexts, check French and non-French first-visit detection, manual switching in both directions, and whether an explicit choice survives navigation and a return visit. Audit visible English text separately from script, style, and SVG content. On products with 3D, compare the localized gold option values with the viewer's model-map keys, then change the gold option in the browser and verify that the model actually changes. Smoke-test product pages with custom scripts rather than relying only on the common template.

## Audit de finalisation Shopify avant livraison

Ne jamais conclure que la boutique est prête à encaisser parce que les produits sont disponibles à la vente. Contrôler séparément le catalogue, les paiements, la facturation, l'identité commerciale et les politiques.

### 1. Recouper le dossier de livraison et le catalogue réel

```bash
cd /projects/elie/sir-edmund
sed -n '/^## Ce qu.il reste/,/^## Conseiller/p' README.md
D=livraison-client/04-mode-d-emploi/Sir-Edmund-Document-de-transfert.pdf
for p in 3 14 15 16; do pdftotext -f "$p" -l "$p" -layout "$D" -; done
walter-python tools/shopify.py '{ products(first:60,query:"status:active"){nodes{title handle totalInventory priceRangeV2{minVariantPrice{amount}} variants(first:1){nodes{availableForSale}} media(first:1){nodes{id}}} pageInfo{hasNextPage endCursor}} pages(first:40){nodes{title handle isPublished}} }'
```

Paginer si nécessaire. Signaler les prix nuls, les médias absents et les indisponibilités. La première variante ne constitue qu'un contrôle rapide. Préférer l'API Admin au catalogue public `/products.json` si celui-ci renvoie une réponse non JSON.

### 2. Vérifier les réglages dans l'administration, en lecture seule

```bash
W='timeout 40 /opt/walter-core/bin/walter-browser -s se-admin'
A=https://admin.shopify.com/store/fibgvb-e3
$W url >/dev/null 2>&1 || $W -e chromium new
$W nav "$A/settings/payments" >/dev/null
sleep 7
$W eval 'location.hostname+location.pathname'
```

Si redirection vers `accounts.shopify.com`, rétablir la connexion autorisée avant de poursuivre. Ne jamais enregistrer les identifiants, codes temporaires ou URL de connexion dans les notes. Réutiliser la même session authentifiée : les sessions Chromium parallèles ne garantissent pas le partage de la connexion.

```bash
for p in payments general billing legal sales_channels; do
  $W nav "$A/settings/$p" >/dev/null
  sleep 7
  echo "=== $p"
  $W eval '[location.hostname+location.pathname, (document.body?.innerText || "").replace(/[\w.-]+@/g,"…@").replace(/\n+/g," | ").slice(0,3500)]'
done
```

Vérifier le chemin final et le contenu de chaque écran. Si le corps est vide, attendre et relire : Shopify peut avoir changé de route avant le rendu du DOM. Un timeout de navigation ne prouve pas un échec de connexion. Pour les politiques, contrôler `settings/legal` si `settings/policies` ne donne pas le bon écran.

- **Payments** : rechercher `Complete setup`, les demandes de vérification et l'état des versements. Distinguer moyens de paiement actifs et possibilité de recevoir les fonds.
- **General** : rechercher `Add business details` et les informations commerciales manquantes ou incohérentes. Faire confirmer les données plutôt que les deviner.
- **Billing** : faire confirmer au propriétaire son moyen de paiement de l'abonnement, distinct du compte de versement. Ne pas recopier de données bancaires.
- **Legal** : vérifier chaque politique publiée, pas seulement les conditions générales.
- **Sales channels** : distinguer canal installé, invitation acceptée et configuration terminée. Ne pas présenter un canal marketing facultatif comme un blocage des ventes.

### 3. Contrôler les URL publiques indépendamment

```bash
for p in pages/conditions-generales-de-vente pages/mentions-legales pages/retours pages/garantie-a-vie policies/legal-notice policies/refund-policy policies/shipping-policy policies/privacy-policy policies/terms-of-service; do
  curl -sSL -m 20 -o /dev/null -w '%{http_code} %{url_effective}\n' "https://sir-edmund.com/$p"
done
$W close >/dev/null
```

Une page personnalisée et une politique Shopify native sont deux ressources distinctes. Un 404 sur un chemin supposé ne suffit pas à conclure à l'absence du contenu : recouper les handles, le pied de page et l'administration. Vérifier aussi les redirections et le contenu des réponses 200.

### 4. Restituer les actions restantes

Séparer les blocages d'encaissement, les démarches réservées au propriétaire, les corrections techniques et les options marketing. Pour chaque action restante, donner le chemin exact dans Settings, le bouton visible et les pièces à préparer. Ne pas réutiliser un ancien état de paiement comme vérité actuelle. Si la livraison doit être actualisée, inspecter `tools/transfert/*.modele.*`, sauvegarder les modèles et `README.md` sous `/user/Lucas/backups/changes/` avant modification, puis synchroniser le guide de démarrage et le guide agent. Ne pas publier de politique, modifier les réglages financiers ou envoyer le dossier sans autorisation.
