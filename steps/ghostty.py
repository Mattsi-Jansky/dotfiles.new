from framework import runner
from framework.providers.snap import install_snap_packages, SnapPackage
from framework.providers.symlinks import symlink_dotfiles, Dotfile
from framework.result import Result, failed, ok, skipped
from framework.shell import run

install_snap_packages("Ghostty", [
    SnapPackage("ghostty", classic=True),
], skip_in_test=True)

symlink_dotfiles("Ghostty", [
    Dotfile("config/ghostty/config.ghostty", "~/.config/ghostty/config.ghostty"),
    # Ghostty cannot restore tabs on Linux, so ghostty-session snapshots them
    # from a user service and reopens them on request.
    Dotfile("config/ghostty/ghostty-session", "~/.local/bin/ghostty-session"),
    Dotfile("config/ghostty/ghostty-session.service", "~/.config/systemd/user/ghostty-session.service"),
])


@runner.step(group="Ghostty", name="Tab snapshot service", skip_in_test=True)
def enable_session_service() -> Result:
    unit = "ghostty-session.service"
    if run(f"systemctl --user is-enabled {unit}").success and run(f"systemctl --user is-active {unit}").success:
        return skipped("already running")
    result = run(f"systemctl --user daemon-reload && systemctl --user enable --now {unit}")
    return ok("enabled") if result.success else failed(result.output.strip())
