---
name: security-key-git-signing
description: Checks whether a signed git commit or tag needs a hardware security key (an OpenPGP smart card, or a FIDO security key used for SSH signing) and whether it is plugged in. Use before git commit, merge, rebase, cherry-pick, revert, am or tag, only when commit.gpgsign or tag.gpgsign is on or the command signs (-S, -s, -u). Asks for the key only when the check finds it is needed and missing.
---

# Security key git signing

When git signs with a key held on a hardware security key that isn't plugged in, signing fails with an unhelpful error such as `gpg failed to sign the data`, sometimes halfway through a rebase or merge. One check, run before the git command, says whether this signing needs a hardware key at all and whether it is present.

Most signing setups don't use a hardware key. Ask for one only when the check says `missing`.

`<scripts>` below is the `scripts/` directory beside this `SKILL.md`; use its absolute path.

## When to check

Before a git operation that may sign: `commit` (including `--amend`), `merge`, `rebase`, `cherry-pick`, `revert`, `am`, or `tag`.

Skip the check when:

- the command has `--no-gpg-sign`, or
- the check already said `not-needed` in this session and git's signing config hasn't changed since.

## Check

```bash
bash <scripts>/check.sh commit
```

Use `tag` instead of `commit` for `git tag`. Add `--sign` when the command signs explicitly (`-S`, `--gpg-sign`, `tag -s`), or `--key <key>` for `-S<key>` or `tag -u <key>`.

The script reads git's signing config and prints one line:

| First word | Meaning | Then |
|---|---|---|
| `not-needed` | Git won't sign, or signs with a software key | Run the git command |
| `present` | The key is on a hardware key that is plugged in | Run the git command. Tell the user to enter the PIN or touch the key if asked |
| `missing` | The key is on a hardware key that isn't plugged in | Ask for the key (below) |
| `unknown` | The check couldn't tell, for example in a sandbox that can't reach gpg | Run the git command. Ask for the key only if signing then fails with a card or device error |

## Ask for the key

Only on `missing`. Don't run the git command. Tell the user:

```text
Your security key isn't plugged in. Insert it, then tell me to continue.
```

Wait for them, run the check again, then run the git command.

## PIN and touch prompts

Agents run git without a terminal, so a terminal pinentry such as `pinentry-curses` can't ask for a card's PIN and signing fails. If that happens, tell the user to set a graphical `pinentry-program` in `~/.gnupg/gpg-agent.conf`.

## Common mistakes

- **Asking for a key the check didn't call `missing`.** A key ID or a `gpgsign` setting alone says nothing about where the key lives.
- **Retrying in a loop.** Ask once and wait. The user may need to find the key, enter a PIN or touch it.
- **Turning signing off to get past the check.** Never add `--no-gpg-sign` or change `commit.gpgsign` to work around a missing key. Ask the user.
