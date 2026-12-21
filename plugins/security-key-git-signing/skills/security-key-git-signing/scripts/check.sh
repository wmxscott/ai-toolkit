#!/bin/bash
# Prints one line saying whether the next signed git operation needs a hardware
# security key, and whether that key is plugged in:
#   not-needed: <why>   run the git command
#   present: <why>      run the git command; the user may need to enter a PIN or touch the key
#   missing: <why>      ask the user to insert the key first
#   unknown: <why>      run the git command; ask for the key only if signing fails
# Always exits 0.

usage() {
    echo "usage: check.sh [commit|tag] [--sign] [--key <key>]" >&2
    exit 2
}

op=commit
sign=
key=
while [ $# -gt 0 ]; do
    case "$1" in
        commit | tag) op=$1 ;;
        --sign) sign=1 ;;
        --key)
            [ $# -ge 2 ] || usage
            key=$2
            sign=1
            shift
            ;;
        *) usage ;;
    esac
    shift
done

say() {
    echo "$1"
    exit 0
}

command -v git >/dev/null 2>&1 || say "unknown: git not found"

if [ -z "$sign" ] && [ "$(git config --bool --get "$op.gpgsign" 2>/dev/null)" != true ]; then
    say "not-needed: git won't sign this $op"
fi

[ -n "$key" ] || key=$(git config --get user.signingkey 2>/dev/null)
format=$(git config --get gpg.format 2>/dev/null)

check_openpgp() {
    local program listing token
    program=$(git config --get gpg.openpgp.program 2>/dev/null || git config --get gpg.program 2>/dev/null || echo gpg)
    command -v "$program" >/dev/null 2>&1 || say "unknown: $program not found"
    if [ -z "$key" ]; then
        key=$(git var GIT_COMMITTER_IDENT 2>/dev/null | sed 's/>.*/>/')
    fi
    [ -n "$key" ] || say "unknown: no signing key or committer identity"

    listing=$("$program" --batch --with-colons --list-secret-keys -- "$key" 2>/dev/null)
    [ -n "$listing" ] || say "unknown: gpg lists no secret key for $key"

    # gpg signs with the newest valid signing key whose secret it holds, in the
    # first matching key block. Field 15 is "+" for a key held in software, "#"
    # for a stub with no secret, or the serial number of the card holding it.
    token=$(printf '%s\n' "$listing" | awk -F: -v want="$key" '
        BEGIN {
            exact = (want ~ /!$/)
            want = toupper(want); sub(/!$/, "", want); sub(/^0X/, "", want)
        }
        $1 == "sec" {
            if (best != "") exit
            pending = 0
        }
        $1 == "sec" || $1 == "ssb" {
            pending = ($12 ~ /s/ && $2 !~ /[erdi]/ && $15 != "" && $15 != "#")
            id = toupper($5); created = $6; tok = $15
            next
        }
        $1 == "fpr" && pending {
            pending = 0
            fpr = toupper($10)
            if (exact && substr(fpr, length(fpr) - length(want) + 1) != want && id != want) next
            if (best == "" || created + 0 > newest) { best = tok; newest = created + 0 }
        }
        END { print best }
    ')

    case "$token" in
        "") say "unknown: no usable secret signing key for $key" ;;
        +) say "not-needed: the signing key is held in software" ;;
    esac
    if "$program" --card-status >/dev/null 2>&1; then
        say "present: the signing key is on a smart card, and a card is plugged in"
    fi
    say "missing: the signing key is on a smart card, and no card is plugged in"
}

key_type() {
    local path line
    case "$key" in
        key::*)
            line=${key#key::}
            echo "${line%% *}"
            ;;
        ssh-* | sk-* | ecdsa-*) echo "${key%% *}" ;;
        *)
            path=$key
            case "$path" in \~/*) path=$HOME/${path#\~/} ;; esac
            if [ -f "$path.pub" ]; then
                path=$path.pub
            fi
            [ -f "$path" ] || return
            line=$(head -n 1 "$path" 2>/dev/null)
            case "$line" in
                ssh-* | sk-* | ecdsa-*) echo "${line%% *}" ;;
                *) line=$(ssh-keygen -l -f "$path" 2>/dev/null) && echo "${line##*(}" ;;
            esac
            ;;
    esac
}

check_ssh() {
    local command type
    if [ -z "$key" ]; then
        command=$(git config --get gpg.ssh.defaultKeyCommand 2>/dev/null)
        [ -n "$command" ] && key=$(sh -c "$command" 2>/dev/null | head -n 1)
    fi
    [ -n "$key" ] || say "unknown: no SSH signing key configured"
    type=$(key_type)
    [ -n "$type" ] || say "unknown: can't read the SSH signing key's type"
    case "$type" in
        sk-* | *-SK*) ;;
        *) say "not-needed: the SSH signing key is not a security key" ;;
    esac
    command -v fido2-token >/dev/null 2>&1 ||
        say "unknown: the SSH signing key is on a FIDO security key; fido2-token isn't installed to check for it"
    if [ -n "$(fido2-token -L 2>/dev/null)" ]; then
        say "present: the SSH signing key is on a FIDO security key, and one is plugged in"
    fi
    say "missing: the SSH signing key is on a FIDO security key, and none is plugged in"
}

case "${format:-openpgp}" in
    openpgp) check_openpgp ;;
    ssh) check_ssh ;;
    *) say "unknown: git signs with $format, which this check doesn't cover" ;;
esac
