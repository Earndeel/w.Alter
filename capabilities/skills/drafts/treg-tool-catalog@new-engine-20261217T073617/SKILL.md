---
name: treg-tool-catalog
description: "Use when a task needs external or live data or a generative model through treg (SEO/SERP, backlinks, social profiles, people/company enrichment, ads, scraping, image/video/voice), billed per call to Monsieur's treg team."
---

# treg — catalogue d'outils pour agents

Compte de Monsieur (lucas.jouvencon@gmail.com), équipe `lucas-s-team-z35ng5`, intégré le 2026-12-17.

## Accès
- Clé : Bitwarden « W.Alter · treg » (champ `password`), fiche d'autorisation `/user/Lucas/accounts/treg.toml`
  (grant `treg`, lecteur `treg`, variable `TREG_TOKEN`). Jamais dans un fichier ni dans une commande.
- CLI : `walter-treg <commande>` (= `/root/.local/bin/treg` avec la clé injectée par `walter-secret grant exec`).
  Ne pas lancer `treg login` : `~/.treg/config.json` reste volontairement sans jeton.

## Boucle
1. `walter-treg catalog search "<le besoin, pas le fournisseur>"` — outils et prix.
2. `walter-treg catalog get <id>` — paramètres, prix, ligne d'appel prête.
3. `walter-treg call <id> --query k=v` ou `--data '{...}'`.
- Tâche courante (scrape, recherche web, Google, e-mail, profil social) : préférer l'outil routé `treg.<capacité>`.
- `walter-treg balance` avant une boucle ou une génération ; annoncer le coût total attendu à Monsieur.
- Aucun outil (`verdict: none`) : `walter-treg catalog request "<besoin>"`.
- Guide complet du fournisseur : `/root/.claude/skills/treg/SKILL.md` ou https://treg.to/skill.md.

## Pièges
- Le solde est prépayé (1 $ offert à l'ouverture) : un 402 `insufficient_balance` demande une recharge, à faire valider par Monsieur.
- Ne pas installer les skills optionnels (`treg skill bootstrap`) sans son accord.
