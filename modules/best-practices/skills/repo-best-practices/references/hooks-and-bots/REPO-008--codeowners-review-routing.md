---
type: Best-Practice Rule
title: A `CODEOWNERS` file for review routing
description: Keep a `CODEOWNERS` file for review routing, with an explicit owner for `.github/` and the file itself.
tags: [code-review]
---

**What.** Keep a `CODEOWNERS` file (for example `.github/CODEOWNERS`)
naming who is requested for review when a pull request touches a path, and
give `.github/` — including `CODEOWNERS` itself — an explicit owner.

**Why.** Without it, review routing relies on manual reviewer assignment,
and sensitive workflow or policy files can be modified without security or
release-owner sign-off. It also enables requiring code-owner approval in
Repository Rulesets ([REPO-023](../github-actions/REPO-023--default-branch-rulesets.md)).
Source: https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners.md

> Code owners are automatically requested for review when someone opens a pull request that modifies code that they own.

**How.**

```text
# Review routing: every path needs an owner's review once branch rulesets require code-owner review.
* @myorg/maintainers
# The last matching pattern wins, so this line comes after `*`: workflows, Dependabot config,
# actions.lock (REPO-011), and this file itself require release-owner review.
/.github/ @myorg/release-owners
```

Give `.github/` (or at least `/.github/CODEOWNERS` and `/.github/workflows/`)
an explicit owner. A workflow edit executes with the repository's token and
secrets, and a `CODEOWNERS` edit rewrites who approves everything else.
Sources: https://docs.github.com/en/actions/reference/security/secure-use.md
and https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners.md

> if all your workflow files are stored  `.github/workflows`, you can add this directory to the code owners list, so that any proposed changes to these files will first require approval from a designated reviewer.

> To protect a repository fully against unauthorized changes, you also need to define an owner for the CODEOWNERS file itself. The most secure method is to define a CODEOWNERS file in the `.github` directory of the repository and define the repository owner as the owner of either the CODEOWNERS file (`/.github/CODEOWNERS @owner_username`) or the whole directory (`/.github/ @owner_username`).

**When NOT to apply.** A solo repository with no second reviewer gets
little enforcement from `* @same-person`, though keeping a placeholder file
makes onboarding a second maintainer frictionless.
