# security-key-git-signing

Stops the agent from running a signed git operation while the hardware security key that holds the signing key is unplugged, and stays out of the way when signing doesn't need one.

Without it, the agent runs `git commit`, the signing tool can't reach the key, and git fails with an error such as `gpg failed to sign the data`, sometimes halfway through a rebase or merge. The `security-key-git-signing` skill runs one check first and asks you to insert the key only when this signing needs it and it isn't there.

It covers:

- GPG signing (`gpg.format` unset or `openpgp`) with the signing key on an OpenPGP smart card, such as a YubiKey or Nitrokey
- SSH signing (`gpg.format = ssh`) with a FIDO security key (`sk-ssh-ed25519` or `sk-ecdsa-sha2-nistp256`), resident or not

A software GPG or SSH key, or signing turned off, passes straight through.

## Install

Claude Code:

```sh
claude plugin marketplace add wmxscott/ai-toolkit
claude plugin install security-key-git-signing@ai-toolkit
```

Codex:

```sh
codex plugin marketplace add wmxscott/ai-toolkit
codex plugin add security-key-git-signing@ai-toolkit
```

Needs `git` and bash. GPG signing needs GnuPG; checking for a FIDO key needs `fido2-token` from libfido2, which OpenSSH's security-key support installs on most systems. The plugin is a single skill and its check script, with no hooks. The agent loads it by itself before signed commits and tags.

## What it checks

`skills/security-key-git-signing/scripts/check.sh` reads git's config and prints one line:

| Result | When | The agent |
|---|---|---|
| `not-needed` | `commit.gpgsign` or `tag.gpgsign` is off and the command doesn't sign, or the signing key is a software key | Runs the command |
| `present` | The signing key is on a card or FIDO key, and one is plugged in (`gpg --card-status`, `fido2-token -L`) | Runs the command |
| `missing` | The signing key is on a card or FIDO key, and none is plugged in | Asks you to insert it, waits, checks again |
| `unknown` | The check couldn't tell, for example when gpg is unreachable from a sandbox | Runs the command, and asks only if signing fails |

For GPG it looks at the key gpg will actually sign with: the newest usable signing key or subkey for `user.signingkey` (or the committer's identity when that is unset). An encryption subkey on a card doesn't count. For SSH it reads the type of `user.signingkey`, or of the first key `gpg.ssh.defaultKeyCommand` prints.

It never retries in a loop and never turns signing off to get past a missing key.

## PIN and touch prompts

Agents run git without a terminal, so gpg-agent can't ask for a card's PIN with a terminal pinentry such as `pinentry-curses`. Set a graphical `pinentry-program` in `~/.gnupg/gpg-agent.conf`: `pinentry-mac` on macOS, `pinentry-gnome3` or `pinentry-qt` on Linux. For FIDO keys, ssh-keygen asks for a touch on the key itself, and for a PIN through `SSH_ASKPASS` when the key needs one.

On macOS, [seckey-dialog](https://github.com/wmxscott/seckey-dialog) is an optional companion: one native dialog program for gpg-agent's PIN prompts and ssh's security-key touch and PIN prompts.

## Agent support

| Agent | Manifest |
|---|---|
| Claude Code | `.claude-plugin/plugin.json` |
| Codex | `plugin.json` ([Agent Plugins](https://agent-plugins.org) format) |

Both load the same `skills/` directory.
