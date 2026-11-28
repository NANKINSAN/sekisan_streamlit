"""PyInstaller (.exe) launcher wrapper invoking Streamlit CLI for app.py."""

from __future__ import annotations

import sys

from streamlit.web import cli as stcli

from utils.paths import get_resource_path


def main() -> None:
    app_path = get_resource_path("app.py")
    extra_args = sys.argv[1:]
    sys.argv = [
        "streamlit",
        "run",
        str(app_path),
        "--global.developmentMode=false",
        "--browser.gatherUsageStats=false",
        *extra_args,
    ]
    sys.exit(stcli.main())


if __name__ == "__main__":
    main()
