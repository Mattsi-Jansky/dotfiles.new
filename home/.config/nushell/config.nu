$env.config.show_banner = false

# Per-tab history: up-arrow only walks this session's commands, while
# Ctrl+R and `history` still search across all sessions. Isolation needs sqlite.
$env.config.history.file_format = "sqlite"
$env.config.history.isolation = true

# Starship prompt
use ~/.cache/starship/init.nu

# Transient prompt: once a command is submitted, collapse its two-line prompt
# to a single "❯" (green/red by exit status), like p10k's transient_prompt.
$env.TRANSIENT_PROMPT_COMMAND = {|| ^starship module character $"--status=($env.LAST_EXIT_CODE)" }
$env.TRANSIENT_PROMPT_COMMAND_RIGHT = ""

# Custom functions
source ~/.config/nushell/funcs.nu

# Fortune prompt
fortune | randomsay | lolcat

# Reopen the tabs Ghostty had before it last quit or crashed. Only the first
# shell of a new Ghostty does anything; see config/ghostty/ghostty-session.
if (which ghostty-session | is-not-empty) { ^ghostty-session auto }

# fnm auto-switch on cd (reads .nvmrc)
$env.config = ($env.config
    | upsert hooks { default {} }
    | upsert hooks.env_change { default {} }
    | upsert hooks.env_change.PWD { default [] }
)
$env.config.hooks.env_change.PWD = (
    $env.config.hooks.env_change.PWD | append {||
        if (fnm default | complete | get exit_code) == 0 {
            fnm use --silent-if-unchanged --install-if-missing
        }
    }
)

# Zoxide (autojump replacement)
source ~/.cache/zoxide/init.nu

# Aliases
source ~/.config/nushell/aliases.nu

# mise activation
use ($nu.default-config-dir | path join mise.nu)
