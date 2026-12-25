# Contributing

Start with [README.md](./README.md) to run the app, then [CLAUDE.md](./CLAUDE.md), the map of
where code lives and the rules it follows. How code is shaped (one job per module, one source
of truth, file and function sizes) is
[docs/ENGINEERING_STANDARDS.md](./docs/ENGINEERING_STANDARDS.md).

## A change

1. Branch from the latest `main`. One feature or fix per branch, a few hundred lines at most.
2. Fix the cause, for every input like the one reported, not that one input.
3. Add a test that fails without the change. Tests make no network calls.
4. Run every check before pushing:

   ```bash
   ./scripts/dev.sh check
   ```

5. Open a pull request and fill in the template: what was wrong, what changes for the user,
   what was checked and what was not.
6. Merge when the checks pass and every review comment is answered. `main` takes changes only
   through a pull request.

## Words on screen

Every string lives in `apps/mobile/lib/i18n/en.json` and is translated by hand in the other
seven languages; a test fails on English left in one.

## Never commit

Keys, tokens, `.env` files, or anything about a real user. A security problem goes to
[private reporting](https://github.com/bennnnnn/recall/security/advisories/new), never an issue
([SECURITY.md](./SECURITY.md)).
