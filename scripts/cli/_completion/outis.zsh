#compdef outis outis-backup outis-calendar outis-docs outis-gallery outis-mail outis-mcp outis-memory outis-notes outis-preset outis-research outis-sessions outis-signature outis-skills outis-automations outis-theme outis-webhook
# Zsh tab-completion for the outis umbrella + sub-CLIs.
#
# Drop in any directory on $fpath, e.g.:
#     fpath=(/path/to/outis/scripts/cli/_completion $fpath)
#     autoload -U compinit; compinit
#
# Then `outis <tab>` completes subcommands; `outis mail <tab>`
# completes mail subcommands; `outis-mail <tab>` works the same.

_outis_scripts_dir() {
    local self="${(%):-%x}"
    while [[ -L "$self" ]]; do self="$(readlink "$self")"; done
    cd "${self:h}/.." && pwd
}

typeset -gA _outis_subs

_outis_refresh() {
    _outis_subs=()
    local dir="$(_outis_scripts_dir)"
    local py="$dir/../../venv/bin/python"
    [[ -x "$py" ]] || py="$(command -v python3)"
    local f sub help_out commands
    for f in "$dir"/outis-*; do
        [[ -x "$f" ]] || continue
        case "$f" in
            *.bak|*.pyc|*.pre-*) continue ;;
        esac
        sub="${${f:t}#outis-}"
        help_out=$("$py" "$f" --help 2>/dev/null) || continue
        commands=$(echo "$help_out" | grep -oE '\{[a-z0-9_,-]+\}' | head -1 \
            | tr -d '{}' | tr ',' ' ')
        _outis_subs[$sub]="$commands"
    done
}

_outis() {
    [[ ${#_outis_subs} -eq 0 ]] && _outis_refresh

    local cmd="${words[1]}"

    if [[ "$cmd" == "outis" ]]; then
        if (( CURRENT == 2 )); then
            local -a subs=(${(k)_outis_subs} help)
            _describe 'subcommand' subs
            return
        fi
        local sub="${words[2]}"
        if [[ "$sub" == "help" ]] && (( CURRENT == 3 )); then
            local -a subs=(${(k)_outis_subs})
            _describe 'subcommand' subs
            return
        fi
        if (( CURRENT == 3 )); then
            local -a sc=(${(s/ /)_outis_subs[$sub]})
            _describe 'command' sc
            return
        fi
        return
    fi

    # outis-foo <tab>
    local sub="${cmd#outis-}"
    if (( CURRENT == 2 )); then
        local -a sc=(${(s/ /)_outis_subs[$sub]})
        _describe 'command' sc
        return
    fi
}

_outis "$@"
