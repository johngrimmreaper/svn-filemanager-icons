# Project status

This repository is an initial implementation of a lightweight SVN emblem
overlay package family for Nemo, Caja, and Nautilus.

Implemented:

- BSD 2-Clause project metadata and credits.
- Original SVG hicolor emblems using SVN-specific icon names.
- Pure-Python SVN status parser and status-to-emblem mapper.
- Helper-process based file-manager extension entrypoint for Nautilus, Nemo,
  and Caja.
- Debian packaging split into common icons/core plus one binary package per
  file manager.
- Parser/unit tests and local SVN fixture helper scripts.

Validated in this container:

- `python3 -m unittest discover -s tests -v`
- `python3 -m py_compile` for the extension and helper modules.

Not validated in this container:

- Live SVN integration, because the container does not have the `subversion`
  package installed.
- Binary Debian package build, because the container does not have
  `debhelper-compat (= 13)` installed.
- Real Nemo/Caja/Nautilus GUI behavior, because there is no desktop session.

Recommended next validation on an Ubuntu/Debian workstation or in the user's
existing deb-packages builder:

```bash
python3 -m unittest discover -s tests -v
tools/create-local-svn-fixture.sh
tools/inspect-status.py /path/to/generated/wc
# then build with deb_builder.yml / sbuild and install the Nemo or Caja package
```
