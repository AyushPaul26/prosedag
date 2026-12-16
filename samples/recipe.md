---
title: Classic French Macarons
config: samples/recipe_config.json
---

# French Macaron Production Pipeline

A precision pastry workflow with strict temperature dependencies and resting invariants.
Run with: `prosedag samples/recipe.md --config samples/recipe_config.json check`

## 1. Dry Base Preparation

Root ingredients and the first processing step. Both ingredients feed directly into the
integration step in §3.

- **Ingredient (Almond Flour):** Super-fine blanched almond flour, sifted twice to
  remove all coarse granules before combining.

- **Ingredient (Powdered Sugar):** Confectioner's sugar blended with dry starch base.

- **Step (Sift Dry Mix):** Pulse almond flour and powdered sugar together in a food
  processor, then sift to remove granules exceeding 1 mm. [→ @ingredient:almond-flour, @ingredient:powdered-sugar (uses)]
  > [edge: feeds] -> @step:macaronage

## 2. Meringue Aeration

Protein foam construction. Fat contamination at any point collapses the foam structure
and cannot be recovered.

**Constraint (Fat Exclusion):** Mixing bowl and whisk must be wiped with vinegar before use. Residual yolk
or grease prevents protein foam from expanding, making a stiff meringue
impossible regardless of technique.

> [edge: constrains] -> @step:whip-meringue

- **Ingredient [Fresh] (Aged Egg Whites):** Egg whites separated 24 hours prior and
  brought to 20°C room temperature before whipping.

- **Step (Whip Meringue):** Whip egg whites to soft peaks, gradually adding sugar
  until stiff, glossy peaks form. [ref: @ingredient:aged-egg-whites]
  > [edge: feeds] -> @step:macaronage

  - **Risk (Overwhipping):** Dry, clumping meringue that separates on contact with
    the dry mix and cannot be reincorporated.

## 3. Integration: Macaronage & Piping

Critical folding step where meringue proteins integrate with the dry base to form the
final batter. Correct consistency is the ribbon test; pipe immediately after.

- **Step (Macaronage):** Fold sifted dry mix into meringue until batter falls in a
  continuous ribbon (figure-8 test passes). [ref: @step:sift-dry-mix, @step:whip-meringue]
  > [edge: enables] -> @step:pipe-rounds

- **Step (Pipe Rounds):** Pipe 1.5-inch rounds onto heavy silicone baking sheets,
  tapping sheet firmly to release trapped air. [ref: @step:macaronage]
  > [edge: requires] -> @constraint:resting-window

## 4. Resting & Thermal Expansion

The dried surface skin forces steam out the base edge during baking, forming the
signature ruffled feet. Skipping the rest produces cracked surfaces instead.

- **Constraint (Resting Window):** Piped shells must rest 30–45 minutes uncovered
  until a matte skin forms that does not stick to a dry finger. [ref: @step:pipe-rounds]
  > [edge: gates] -> @step:bake-shells

  - **Risk (Cracked Tops):** Skipping the resting step allows steam to rupture the shell
    surface rather than lifting the base.

- **Step (Bake Shells):** Bake at 150°C (300°F) for 14 minutes. The skin directs
  steam outward, raising the characteristic feet. [ref: @constraint:resting-window]
  > [edge: yields] -> @outcome:macaron-shells

- **Outcome (Macaron Shells):** Smooth domed tops with ruffled feet and chewy interior
  crumb. [ref: @step:bake-shells]

---

## Graph queries

```bash
# Structural audit: is this recipe graph sound?
prosedag samples/recipe.md --config samples/recipe_config.json check
# === Audit (13 nodes, 12 edges) ===
# Cycles:  [PASS] 0
# Orphans: [PASS] 0

# If the resting window is skipped, what is affected downstream?
prosedag samples/recipe.md --config samples/recipe_config.json descendants @constraint:resting-window
# Descendants: ['@step:bake-shells', '@outcome:macaron-shells']

# Full dependency chain to the final outcome
prosedag samples/recipe.md --config samples/recipe_config.json ancestors @outcome:macaron-shells

# All detected nodes and their parent edges
prosedag samples/recipe.md --config samples/recipe_config.json edges
```
