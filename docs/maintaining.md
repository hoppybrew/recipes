# Looking after this repository

## A submission

1. Read the issue as a person would: is it a real recipe, in the author's own
   words, without a brand name? Does a cider with a fermentable sweetener have
   sorbate and Campden before it?
2. Add the label **accepted**. Only somebody with write access can do this; the
   workflow checks it.
3. A comment appears on the issue with a link. Open it, press **Create pull
   request**, read the file once more, wait for the green check, and merge.
   Merging publishes.

If the recipe is refused, the workflow says why on the issue and takes the label
off. Ask the author to edit the issue, then add the label again.

## A rating

The score counts by itself, and the issue is closed with a thank you. Three
things need you:

- **A note:** read it. If it is about the brew and names nobody, add the label
  **note ok**. It is on the site a few minutes later. When the note is edited
  afterwards it disappears until you take the label off and add it again.
- **A rating that is not honest:** close the issue as **not planned** (reopen it
  first if it is closed). It no longer counts.
- **A rating that could not be read** stays open, with the reason on it.

`python3 scripts/ratings.py fetch` reads them all from the issues each time the
site is built. Nothing about ratings is kept in the repository itself.

## Taking a recipe down

Delete `recipes/<slug>.json` and merge. The site follows in a few minutes, and
HoppyBrew installs within about an hour, when their copy of the list is old.
Copies people already made stay theirs.

Take it down first when somebody says it is theirs, and talk about it after.
Removing a file from the history means rewriting it (`git filter-repo`) and
asking GitHub to clear its caches. Do that for private details or a legal
claim, not for a change of mind.

## Settings this repository needs

- **Pages:** Settings, Pages, Source: GitHub Actions.
- **Actions, General, Workflow permissions:** "Read repository contents". The
  workflows ask for what they need themselves.
- **Labels:** `submission`, `accepted`, `removal`, `rating`, `note ok`.
- **A rule for `main`:** changes through a pull request, the check `validate`
  must pass, no force pushes.

## How a submission is kept from doing harm

- The issue is read from the event file, never written into a shell command.
- The step that reads it has no token.
- The file name is made from the recipe's name by our own code: a to z, digits
  and hyphens. A slug in the submission is ignored.
- Of a rating only the score counts by itself. Its note is plain text, and is
  shown only as a maintainer has read it.
- The checks refuse anything but the keys of the format, plain text and
  plausible numbers.
- The result is a branch, and a pull request that a person opens. It is never a
  commit on `main`.
- HoppyBrew does not trust this site either: it checks every file again.
