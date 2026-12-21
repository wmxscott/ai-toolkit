"""Runs scripts/check.sh against git config in a scratch repository, with stub gpg and
fido2-token on a PATH that holds nothing else but the tools the script needs."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
SKILL_DIR = PLUGIN / "skills" / "security-key-git-signing"
SKILL = (SKILL_DIR / "SKILL.md").read_text()
CHECK = SKILL_DIR / "scripts" / "check.sh"
TOOLS = ["bash", "git", "sed", "awk", "head", "sh", "cat"]

STUB_GPG = """#!/bin/bash
printf '%s\\n' "$*" >> "$STUB_LOG"
case "$*" in
    *--list-secret-keys*) cat "$GPG_LISTING" ;;
    *--card-status*) exit "$CARD_STATUS" ;;
esac
"""

STUB_FIDO = """#!/bin/bash
printf 'fido2-token %s\\n' "$*" >> "$STUB_LOG"
cat "$FIDO_DEVICES"
"""

SK_PUB = "sk-ssh-ed25519@openssh.com AAAAGnNrLXNzaC1lZDI1NTE5QG9wZW5zc2guY29t test"
SOFT_PUB = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIA test"
CARD = "D2760001240100000006123456780000"


def key(kind, token, caps="s", created=1700000000, validity="u", keyid="0000000000000000"):
    fpr = keyid.rjust(40, "0")
    fields = [
        kind,
        validity,
        "255",
        "22",
        keyid,
        str(created),
        "",
        "",
        "",
        "",
        "",
        caps,
        "",
        "",
        token,
    ]
    return ":".join(fields) + f":::\nfpr:::::::::{fpr}:\n"


def uid():
    return "uid:u::::1700000000::HASH::Test User <test@example.invalid>::::::::::0:\n"


class Sandbox:
    def __init__(self, root: Path):
        self.home = root / "home"
        self.home.mkdir()
        (self.home / ".gitconfig").write_text(
            "[user]\n\tname = Test User\n\temail = test@example.invalid\n"
        )
        self.bin = root / "bin"
        self.bin.mkdir()
        for tool in TOOLS:
            (self.bin / tool).symlink_to(shutil.which(tool))
        self.stub("gpg", STUB_GPG)
        self.log = root / "stub.log"
        self.listing = root / "listing"
        self.devices = root / "devices"
        self.listing.write_text("")
        self.devices.write_text("")
        self.repo = root / "repo"
        self.env = {
            "HOME": str(self.home),
            "PATH": str(self.bin),
            "GIT_CONFIG_NOSYSTEM": "1",
            "STUB_LOG": str(self.log),
            "GPG_LISTING": str(self.listing),
            "FIDO_DEVICES": str(self.devices),
            "CARD_STATUS": "0",
        }
        subprocess.run(["git", "init", "-q", str(self.repo)], env=self.env, check=True)

    def stub(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text(body)
        path.chmod(0o755)

    def config(self, **settings: str) -> None:
        for name, value in settings.items():
            subprocess.run(
                ["git", "config", name.replace("_", "."), value],
                cwd=self.repo,
                env=self.env,
                check=True,
            )

    def keys(self, *records: str) -> None:
        self.listing.write_text("".join(records))

    def check(self, *args: str) -> str:
        result = subprocess.run(
            ["bash", str(CHECK), *args],
            cwd=self.repo,
            env=self.env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.count("\n") == 1, result.stdout
        return result.stdout.split(":", 1)[0]

    def calls(self) -> list[str]:
        return self.log.read_text().splitlines() if self.log.exists() else []


@pytest.fixture
def box(tmp_path):
    return Sandbox(tmp_path)


@pytest.fixture
def gpg_box(box):
    box.config(commit_gpgsign="true", user_signingkey="ABCD")
    return box


def test_frontmatter():
    frontmatter = re.match(r"---\nname: (.+)\ndescription: (.+)\n---\n", SKILL)
    assert frontmatter
    assert frontmatter[1] == "security-key-git-signing"
    assert len(frontmatter[2]) <= 1024
    assert ": " not in frontmatter[2]


def test_skill_runs_the_script():
    assert "bash <scripts>/check.sh commit" in SKILL
    assert "`scripts/` directory beside this `SKILL.md`" in SKILL
    for word in ("not-needed", "present", "missing", "unknown"):
        assert f"| `{word}` |" in SKILL


def test_never_turns_signing_off():
    assert "Never add `--no-gpg-sign`" in SKILL


def test_bad_arguments(box):
    result = subprocess.run(["bash", str(CHECK), "push"], env=box.env, capture_output=True)
    assert result.returncode == 2


@pytest.mark.parametrize("op", ["commit", "tag"])
def test_signing_off(box, op):
    box.config(**{f"{op}_gpgsign": "false"})
    assert box.check(op) == "not-needed"
    assert box.calls() == []


@pytest.mark.parametrize(("op", "setting"), [("commit", "tag"), ("tag", "commit")])
def test_each_operation_reads_its_own_setting(box, op, setting):
    box.config(**{f"{setting}_gpgsign": "true"})
    assert box.check(op) == "not-needed"
    assert box.calls() == []


@pytest.mark.parametrize("value", ["true", "yes", "on", "1"])
def test_signing_on_for_any_spelling(gpg_box, value):
    gpg_box.config(commit_gpgsign=value)
    gpg_box.keys(key("sec", CARD))
    assert gpg_box.check() == "present"


def test_sign_flag_overrides_config(box):
    box.config(user_signingkey="ABCD")
    box.keys(key("sec", CARD))
    assert box.check("--sign") == "present"


def test_key_flag_signs_with_that_key(box):
    box.config(user_signingkey="ABCD")
    box.keys(key("sec", "+"))
    assert box.check("tag", "--key", "EF01") == "not-needed"
    assert box.calls() == ["--batch --with-colons --list-secret-keys -- EF01"]


def test_software_key_never_asks_for_a_card(gpg_box):
    gpg_box.keys(key("sec", "+", caps="scSC"), uid())
    assert gpg_box.check() == "not-needed"
    assert not any("--card-status" in call for call in gpg_box.calls())


@pytest.mark.parametrize(("status", "verdict"), [("0", "present"), ("2", "missing")])
def test_card_key(gpg_box, status, verdict):
    gpg_box.env["CARD_STATUS"] = status
    gpg_box.keys(key("sec", "#", caps="cSC"), uid(), key("ssb", CARD))
    assert gpg_box.check() == verdict


def test_encryption_subkey_on_a_card_does_not_count(gpg_box):
    gpg_box.env["CARD_STATUS"] = "2"
    gpg_box.keys(key("sec", "+", caps="scESC"), uid(), key("ssb", CARD, caps="e"))
    assert gpg_box.check() == "not-needed"


def test_newest_signing_key_wins(gpg_box):
    gpg_box.env["CARD_STATUS"] = "2"
    gpg_box.keys(
        key("sec", CARD, caps="scSC", created=1600000000),
        key("ssb", "+", created=1700000000, keyid="1111111111111111"),
    )
    assert gpg_box.check() == "not-needed"


@pytest.mark.parametrize("validity", ["e", "r"])
def test_expired_or_revoked_keys_are_skipped(gpg_box, validity):
    gpg_box.env["CARD_STATUS"] = "2"
    gpg_box.keys(
        key("sec", CARD, caps="scSC", created=1600000000),
        key("ssb", "+", created=1700000000, validity=validity, keyid="1111111111111111"),
    )
    assert gpg_box.check() == "missing"


def test_exact_key_selects_that_subkey(gpg_box):
    gpg_box.env["CARD_STATUS"] = "2"
    gpg_box.config(user_signingkey="0x2222222222222222!")
    gpg_box.keys(
        key("sec", "+", caps="scSC", created=1700000000),
        key("ssb", CARD, created=1600000000, keyid="2222222222222222"),
    )
    assert gpg_box.check() == "missing"


def test_first_matching_key_block_wins(gpg_box):
    gpg_box.env["CARD_STATUS"] = "2"
    gpg_box.keys(
        key("sec", "+", caps="scSC", created=1600000000),
        uid(),
        key("sec", CARD, caps="scSC", created=1700000000, keyid="3333333333333333"),
    )
    assert gpg_box.check() == "not-needed"


@pytest.mark.parametrize(
    "records",
    [
        "",
        key("sec", "#", caps="scSC"),
        key("sec", "", caps="scSC"),
        key("sec", "+", caps="cSC") + key("ssb", CARD, caps="e"),
    ],
)
def test_no_usable_secret_key(gpg_box, records):
    gpg_box.keys(records)
    assert gpg_box.check() == "unknown"


def test_committer_identity_without_a_signing_key(box):
    box.config(commit_gpgsign="true")
    box.keys(key("sec", "+", caps="scSC"))
    assert box.check() == "not-needed"
    assert box.calls() == [
        "--batch --with-colons --list-secret-keys -- Test User <test@example.invalid>"
    ]


@pytest.mark.parametrize("setting", ["gpg_program", "gpg.openpgp_program"])
def test_gpg_program(gpg_box, setting):
    gpg_box.stub("gpg2", STUB_GPG)
    gpg_box.config(**{setting: "gpg2"})
    gpg_box.keys(key("sec", CARD, caps="scSC"))
    assert gpg_box.check() == "present"


def test_gpg_not_installed(gpg_box):
    gpg_box.config(gpg_program="no-such-gpg")
    assert gpg_box.check() == "unknown"


def test_other_format(gpg_box):
    gpg_box.config(gpg_format="x509")
    assert gpg_box.check() == "unknown"


@pytest.fixture
def ssh_box(box):
    box.config(commit_gpgsign="true", gpg_format="ssh")
    box.stub("fido2-token", STUB_FIDO)
    return box


@pytest.mark.parametrize("signingkey", [SOFT_PUB, f"key::{SOFT_PUB}"])
def test_ssh_software_key(ssh_box, signingkey):
    ssh_box.config(user_signingkey=signingkey)
    assert ssh_box.check() == "not-needed"
    assert ssh_box.calls() == []


@pytest.mark.parametrize(
    ("devices", "verdict"), [("", "missing"), ("/dev/hidraw0: x\n", "present")]
)
@pytest.mark.parametrize("form", ["literal", "key::", "public file", "private file", "home"])
def test_ssh_security_key(ssh_box, form, devices, verdict):
    ssh_box.devices.write_text(devices)
    (ssh_box.home / "id_sk.pub").write_text(SK_PUB + "\n")
    (ssh_box.home / "id_sk").write_text("-----BEGIN OPENSSH PRIVATE KEY-----\n")
    signingkey = {
        "literal": SK_PUB,
        "key::": f"key::{SK_PUB}",
        "public file": str(ssh_box.home / "id_sk.pub"),
        "private file": str(ssh_box.home / "id_sk"),
        "home": "~/id_sk",
    }[form]
    ssh_box.config(user_signingkey=signingkey)
    assert ssh_box.check() == verdict
    assert ssh_box.calls() == ["fido2-token -L"]


def test_ssh_default_key_command(ssh_box):
    ssh_box.config(gpg_ssh_defaultKeyCommand=f"echo 'key::{SK_PUB}'; echo '{SOFT_PUB}'")
    assert ssh_box.check() == "missing"


def test_ssh_without_fido2_token(ssh_box):
    (ssh_box.bin / "fido2-token").unlink()
    ssh_box.config(user_signingkey=SK_PUB)
    assert ssh_box.check() == "unknown"


@pytest.mark.parametrize("signingkey", [None, "/no/such/key"])
def test_ssh_unreadable_key(ssh_box, signingkey):
    if signingkey:
        ssh_box.config(user_signingkey=signingkey)
    assert ssh_box.check() == "unknown"
