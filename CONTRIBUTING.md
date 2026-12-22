# Contributing

## A recipe

The easy way is **Share** in HoppyBrew, or
[the form](https://github.com/hoppybrew/recipes/issues/new?template=share-recipe.yml).
What happens then:

1. A maintainer reads it.
2. The maintainer adds the label **accepted**. The recipe is checked, and the
   maintainer opens a pull request that adds it. If something is wrong, the answer on
   your issue says what: edit the issue to fix it.
3. The maintainer merges the pull request, and the recipe is on the site a few
   minutes later.

If you know Git, open a pull request yourself: add `recipes/<slug>.json` and
run the check first.

```bash
python3 scripts/validate.py
```

It needs Python 3.10 or newer and nothing else.

### What makes a recipe welcome

- You wrote it, or you may share it. A list of ingredients can look like
  anybody's; the text around it is always somebody's.
- Its own name. No brand names, and no "clone of".
- A description in your own words: what it is, what it tastes like.
- `"brewed": "yes"` only if you brewed this recipe, and not one like it.
- Plain text, without links.
- For a cider: enough yeast nutrient, and **sorbate together with Campden
  before anything the yeast can ferment** goes in as a sweetener. Without them
  bottles can burst. We do not take a recipe that leaves this out.

### Changing a recipe that is here

Open a pull request, or say what is wrong on an issue. For a mistake, the
recipe is corrected. If you would brew it differently, share yours as a new
recipe. HoppyBrew keeps the credit to the first author when you share a changed
copy.

## The scripts

```bash
python3 -m unittest discover -s tests
python3 scripts/validate.py
python3 scripts/build.py _site
```

Standard library only: the workflows install nothing.
