"""Pathfuzz host-side package.

Robustness testing of QNX 8.0 resource managers by message path.

Pipeline (host side):
    extractor  -> read preprocessed driver headers, describe each message format
    campaign   -> generate malformed messages from the formats, run them on the
                  target (QEMU guest), collect oracle verdicts
    minimiser  -> shrink a failing case to a one-message reproducer
    report     -> emit the honest results table (EVIDENCE / JUDGES / CLAIMS)

Only `extractor` is implemented at day 0 (no SDK required). The others are
skeletons whose interfaces are fixed here and filled once QNX 8.0 builds and a
QEMU target are available (see docs/spike_go_no_go.md, PLAN.md).
"""

__version__ = "0.0.0.dev0"

from .extractor import (  # noqa: F401
    Role,
    MessageField,
    MessageFormat,
    extract_formats,
    extract_from_file,
)
