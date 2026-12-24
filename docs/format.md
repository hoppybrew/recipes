# The recipe format

Version 1. One recipe is one JSON file, `recipes/<slug>.json`. The rules are in
[`schema/recipe.schema.json`](../schema/recipe.schema.json) (JSON Schema
2020-12) and, for what a schema cannot say, in
[`scripts/recipelib.py`](../scripts/recipelib.py).

## In short

- Metric only. Every key that holds a measure ends in its unit: `amount_kg`,
  `time_min`, `temperature_c`, `colour_ebc`. OG and FG are specific gravity.
- A key without a value is left out. There is no `null`.
- Text is plain text: no HTML, no links, no `<` or `>`.
- `slug` is the file name and the address. It never changes, also when the name
  does.

```json
{
  "format_version": 1,
  "slug": "example-pale-ale",
  "name": "Example Pale Ale",
  "beverage_type": "beer",
  "method": "All Grain",
  "style": { "name": "American-Style Pale Ale", "guide": "Brewers Association 2026" },
  "author": "Your name",
  "licence": "CC-BY-4.0",
  "description": "What it is and what it tastes like.",
  "brewed": "yes",
  "date_added": "2026-12-22",
  "tags": ["pale ale", "hoppy"],
  "batch_size_l": 20,
  "boil_size_l": 26,
  "boil_time_min": 60,
  "efficiency_percent": 72,
  "fermentables": [
    { "name": "Pale ale malt", "type": "Grain", "amount_kg": 4.7, "colour_ebc": 6, "yield_percent": 80 }
  ],
  "hops": [
    { "name": "Cascade", "amount_g": 40, "alpha_percent": 6, "form": "Pellet", "use": "Boil", "time_min": 60 },
    { "name": "Cascade", "amount_g": 40, "alpha_percent": 6, "form": "Pellet", "use": "Dry Hop", "days": 4 }
  ],
  "yeasts": [
    { "name": "Clean American ale", "type": "Ale", "form": "Dry", "amount_packages": 1, "attenuation_percent": 77 }
  ],
  "calculated": { "og": 1.052, "fg": 1.012, "abv_percent": 5.25, "ibu": 29.9, "colour_ebc": 9.5 }
}
```

## Things worth knowing

| Key | |
| --- | --- |
| `beverage_type` | `beer` or `cider`. `method`, `hops`, `mash`, `water`, `boil_*`, `efficiency_percent` and the IBU and colour are for beer. |
| `fermentables` | Juice (and water that thins a must) by volume: `amount_l` and `potential_sg`, its own gravity. Everything else by weight: `amount_kg` and `yield_percent`, the extract as a share of the weight. For honey or a concentrate that is its Brix. |
| `not_fermentable` | The yeast leaves it alone: lactose, erythritol. |
| `hops` | A dry hop has `days`. Every other addition has `time_min`. |
| `miscs` | One of `amount_g`, `amount_ml` or `amount_items`. For a cider, `use` says `Must`, `Stabilise` and so on. |
| `targets` | Only when the author aims for another OG or FG than the ingredients work out to, such as a cider that is stopped sweet. |
| `based_on` | The recipe this one was adapted from. Kept, so that its author stays credited. |
| `brewed` | `yes` or `not yet`: whether the author brewed it. |
| `calculated` | Worked out by HoppyBrew. Do not type these: open the recipe in HoppyBrew and choose Share. HoppyBrew works them out again when it shows a recipe. |

What a cider is sweetened with after fermentation is not in `fermentables`,
because it is not part of the OG: write it in `notes`.

## The index

`index.json` on the site is made from the files. It holds what a list needs:
name, type, style, author, a short summary, tags, ingredient names, figures,
and the `path` of each file. Do not edit it; it is not in this repository.

A recipe that somebody has rated also has a `rating` there: the `average` (1 to
5), the `count`, the date of the `newest`, and the `dates` on which the last 50
were sent, so that a reader can work out what is popular now. Its `ratings/<slug>.json` has how
many gave each score, 1 to 5, and up to 20 notes. Both come from the rating
issues; see [maintaining.md](maintaining.md#a-rating). A note belongs to the
person who wrote it, and is not under the recipe's licence.

## Versions

`format_version` goes up when a file would be misread by an older HoppyBrew. A
new optional key does not raise it: HoppyBrew ignores keys it does not know.

## Why not BeerXML or BeerJSON

**BeerXML** has no juice, no cider and no licence.

**[BeerJSON](https://github.com/beerjson/beerjson)** 1.0 was looked at closely.
It does know cider as a recipe type and juice as a fermentable. It was not used
for the files because:

- it has no place for what a public collection needs: the licence, the credit
  to an earlier author, tags, whether it was brewed. Unknown keys are not
  allowed in a recipe, so they could not be added either;
- it cannot say what matters for a cider: whether a juice is pasteurised or has
  preservatives in it, that a sweetener does not ferment, that an addition is a
  nutrient or a stabiliser, or that it goes in at stabilising;
- it asks for a brewhouse efficiency for every recipe, also a cider;
- every amount may be in any of many units. Each reader then has to convert all
  of them, and the figures of a recipe depend on how it does.

Names were borrowed where they fit: `batch_size`, `efficiency`, `mash`,
`fermentation`, `carbonation`, `author`, `notes`, and a style with the guideline
it comes from. Writing BeerJSON from these files is possible and would lose only what
BeerJSON has no word for.
