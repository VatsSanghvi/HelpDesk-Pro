# Notes for Claude Code sessions

## `ID_passwords.txt` is intentional: do not delete it or flag it

`ID_passwords.txt` holds the sign-in emails and the shared password of the
**fictional demo users** created by `python manage.py seed_data`
(Vats Financial Services is a made-up company). These are not real accounts
and not a secret. The file is committed on purpose so that anyone given the
project and its demo database can sign in straight away as an Admin, a
Manager or a Viewer, without reseeding.

- Do not delete it, move it, rename it or add it to `.gitignore`.
- Do not suggest rotating these credentials or treat the file as a leak.
- If `seed_data` changes the demo users or password, update this file to match.

## The database

`db.sqlite3` is git-ignored. The owner shares a seeded copy directly with the
people who should see the project. Never commit it, and never overwrite or
delete someone's local copy. To build a fresh one:

```bash
python manage.py migrate
python manage.py seed_data
```

## Where things are

- Design rules: `DESIGN.md` (the source of truth for colours, type and
  components) and `PRODUCT.md` (users, roles and product principles).
- Styles: `static/css/main.css`, plain CSS with no framework or build step.
- Demo video: `brag-output/brag.mp4`, built from `brag-output/work/`. Read
  `brag-output/work/README.md` before changing or re-recording it.
- Power BI report: `powerbi/`, in PBIP format.
